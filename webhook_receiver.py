#!/usr/bin/env python3
"""webhook_receiver.py - GitHub webhook receiver for the software factory.

What does this do?
  GitHub sends a POST request to this service whenever something happens in a
  repo that has the webhook configured. This service checks whether the event
  is an issue being labelled "factory", "factory:approved",
  "factory:answered", "factory:revise" or "factory:changes-requested", and if
  so, dispatches a factory run for that specific issue number. "approved" and
  "answered" are the human replies that let a paused run go on. "revise" asks
  the factory to rewrite a waiting spec using the human's issue comments.
  "changes-requested" sends a finished (ready) job back to build with the
  human's PR comments.

How the factory is started (JOB_COMMAND):
  The receiver does not know or care whether it runs inside Kubernetes, on a
  developer laptop, or anywhere else. It just runs the command you configure
  via the JOB_COMMAND environment variable, with {issue} replaced by the
  actual issue number. Examples:

    # Kubernetes (default) - uses the in-cluster K8s API, no kubectl needed:
    JOB_COMMAND=k8s-api

    # Any non-Kubernetes setup (VM, Docker Compose, laptop). Use the entrypoint
    # script: it clones or updates the repo and takes a lock, then runs the
    # factory. Set TARGET_REPO, GH_TOKEN, REPO_DIR and LOCK_FILE for it.
    JOB_COMMAND=sh /app/plugins/software-factory/bin/factory-entrypoint run {issue}

    # Calling the factory directly also works, but then YOU must make sure the
    # current directory is an up-to-date checkout of the target repo:
    JOB_COMMAND=python3 /app/plugins/software-factory/bin/factory run {issue}

    # Any other runner - kubectl, a custom script, etc.:
    JOB_COMMAND=kubectl create job factory-{issue} --from=cronjob/software-factory

  The special value "k8s-api" uses the built-in Kubernetes in-cluster client,
  which reads the service account token mounted by K8s automatically. All other
  values are split with shlex and run as a subprocess.

Security model:
  Every request must carry a valid X-Hub-Signature-256 header. GitHub computes
  this as HMAC-SHA256 over the raw request body, using the shared secret you
  set when configuring the webhook. We verify it before doing anything else.
  Requests without a valid signature are rejected with HTTP 401.

How to read this file (top to bottom):
  1. Imports and configuration constants
  2. verify_signature()     - HMAC check
  3. dispatch_job()         - routes to the right backend based on JOB_COMMAND
  4. _dispatch_subprocess() - runs JOB_COMMAND as a subprocess (non-K8s)
  5. _dispatch_k8s_api()    - creates a K8s Job via the in-cluster API
  6. build_job_manifest()   - constructs the K8s Job dict for _dispatch_k8s_api
  7. WebhookHandler         - HTTP request handler
  8. Main entry point
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import shlex
import shutil
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

# ---------------------------------------------------------------------------
# Configuration - all values come from environment variables.
# ---------------------------------------------------------------------------

# WEBHOOK_SECRET: the shared secret you set in the GitHub webhook settings.
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")

# JOB_COMMAND: how to start a factory run for one issue.
#   "k8s-api"  → use the built-in Kubernetes in-cluster client (default in K8s)
#   anything else → split with shlex and run as a subprocess; {issue} is replaced
#                   with the actual issue number before the command runs.
JOB_COMMAND = os.environ.get("JOB_COMMAND", "k8s-api")

# FACTORY_IMAGE: used only when JOB_COMMAND=k8s-api to fill the Job manifest.
FACTORY_IMAGE = os.environ.get("FACTORY_IMAGE", "ghcr.io/marcoippel/software-factory:latest")

# FACTORY_PVC: name of the PersistentVolumeClaim that holds the repo checkout,
# the worktrees and the job state. It must be the same claim the CronJob uses.
FACTORY_PVC = os.environ.get("FACTORY_PVC", "software-factory-pvc")

# TARGET_REPO: the GitHub repo the factory will operate on.
TARGET_REPO = os.environ.get("TARGET_REPO", "")

# FACTORY_LABEL: the issue label that triggers a factory run.
FACTORY_LABEL = os.environ.get("FACTORY_LABEL", "factory")

# The factory pauses twice and waits for a human. These two labels are how the
# human says "go on", so they must also start a run. The names match the
# defaults in bin/factory (labels.approved and labels.answered). If a project
# renames them in factory.yaml, set these variables to the same names.
#   approved: "the spec is OK, go build"
#   answered: "I answered your question"
FACTORY_APPROVED_LABEL = os.environ.get("FACTORY_APPROVED_LABEL", "factory:approved")
FACTORY_ANSWERED_LABEL = os.environ.get("FACTORY_ANSWERED_LABEL", "factory:answered")

# A third human label: "I left feedback on the ready PR, please build again".
# It matches labels.changes_requested in bin/factory. The run it starts is the
# normal `factory run <issue>`; the orchestrator decides whether the job is
# really `ready` and ignores the label otherwise.
FACTORY_CHANGES_REQUESTED_LABEL = os.environ.get(
    "FACTORY_CHANGES_REQUESTED_LABEL", "factory:changes-requested")

# A fourth human label: "I commented on the spec, please rewrite it".
# It matches labels.revise in bin/factory. Like the others it only starts a
# normal `factory run <issue>`; the orchestrator ignores it unless the job
# waits in spec_review.
FACTORY_REVISE_LABEL = os.environ.get("FACTORY_REVISE_LABEL", "factory:revise")

# Every label that starts a run. The labels the factory sets itself (such as
# factory:spec-review) are NOT in this set on purpose: reacting to them would
# make the factory wake itself up in a loop.
TRIGGER_LABELS = {FACTORY_LABEL, FACTORY_APPROVED_LABEL, FACTORY_ANSWERED_LABEL,
                  FACTORY_REVISE_LABEL, FACTORY_CHANGES_REQUESTED_LABEL}

# K8S_NAMESPACE: the namespace where factory Jobs are created (k8s-api mode only).
K8S_NAMESPACE = os.environ.get("K8S_NAMESPACE", "software-factory")

# Port this HTTP server listens on inside the container.
PORT = int(os.environ.get("PORT", "8080"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Security: HMAC-SHA256 signature verification
# ---------------------------------------------------------------------------

def verify_signature(payload: bytes, signature_header: str) -> bool:
    """Return True when the GitHub signature matches the shared secret.

    GitHub computes sha256=HMAC(secret, raw_body) and puts it in the header
    X-Hub-Signature-256. We compute the same thing and compare with
    hmac.compare_digest(), which takes constant time and prevents timing attacks.

    Args:
        payload: the raw (undecoded) request body bytes.
        signature_header: the value of the X-Hub-Signature-256 header.

    Returns:
        True if valid, False if the signature is missing or wrong.
    """
    if not WEBHOOK_SECRET:
        # Fail closed: no secret configured means we reject everything.
        # This prevents an accidentally unconfigured receiver from accepting anything.
        log.error("WEBHOOK_SECRET is not set - rejecting all requests")
        return False

    if not signature_header or not signature_header.startswith("sha256="):
        return False

    expected = "sha256=" + hmac.new(
        WEBHOOK_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()

    # compare_digest takes constant time regardless of where the strings differ,
    # so an attacker cannot measure how close their guess is.
    return hmac.compare_digest(expected, signature_header)


# ---------------------------------------------------------------------------
# Job dispatcher - routes to the right backend based on JOB_COMMAND
# ---------------------------------------------------------------------------

def dispatch_job(issue_number: int) -> bool:
    """Start a factory run for the given issue number.

    Reads JOB_COMMAND and routes to the appropriate backend:
      - "k8s-api"      → create a Kubernetes Job via the in-cluster API
      - anything else  → run as a subprocess with {issue} substituted

    Args:
        issue_number: the GitHub issue number to process.

    Returns:
        True if the job was dispatched successfully, False on any error.
    """
    if JOB_COMMAND == "k8s-api":
        return _dispatch_k8s_api(issue_number)
    return _dispatch_subprocess(issue_number)


# Serialises the subprocess backend: only one run at a time in this process.
# See run() inside _dispatch_subprocess.
_SUBPROCESS_LOCK = threading.Lock()


def _dispatch_subprocess(issue_number: int) -> bool:
    """Run JOB_COMMAND as a subprocess with {issue} replaced by the issue number.

    This backend works anywhere Python runs — no Kubernetes required.
    It is the right choice for local development or any non-K8s environment.

    The command runs in a background thread. We do NOT wait for it, for two
    reasons:
      - A factory run can take an hour. GitHub only waits about 10 seconds for
        an answer and then marks the delivery as failed.
      - This server handles one request at a time. If we waited, /health
        would not answer either, and a liveness probe could kill the pod in
        the middle of a run.
    So "True" here means "the command was started", not "the run succeeded".
    The result is written to the log when the command ends.

    There is no timeout on purpose: the factory has its own limits per agent
    and per check (see `timeouts` in bin/factory).

    The issue number comes from a verified GitHub webhook (HMAC checked before
    this point), so substituting it into the command is safe. We use shlex.split
    instead of shell=True to prevent shell injection from the command template itself.

    Args:
        issue_number: the GitHub issue number to substitute into the command.

    Returns:
        True if the command was started, False if it could not be started
        (for example because the program does not exist).
    """
    # Replace {issue} in the template with the actual issue number.
    cmd_str = JOB_COMMAND.replace("{issue}", str(issue_number))
    cmd = shlex.split(cmd_str)

    # Check the program exists *now*, so a typo in JOB_COMMAND gives GitHub a
    # 500 right away instead of failing silently in the background.
    if not cmd or shutil.which(cmd[0]) is None:
        log.error("Command not found: %s", cmd[0] if cmd else "(empty JOB_COMMAND)")
        return False

    def run() -> None:
        # One run at a time inside this process. Two webhooks close together
        # would otherwise start two factories on the same checkout. (The
        # factory-entrypoint script also has a lock, but a custom JOB_COMMAND
        # may not use that script.)
        with _SUBPROCESS_LOCK:
            log.info("Dispatching via subprocess: %s", cmd)
            try:
                result = subprocess.run(cmd)
            except OSError as e:
                log.error("Could not run %s: %s", cmd, e)
                return
            if result.returncode != 0:
                log.error("Issue #%d: command exited with code %d", issue_number, result.returncode)
            else:
                log.info("Issue #%d: command finished OK", issue_number)

    # daemon=True: when the receiver stops, we do not hang on a running thread.
    threading.Thread(target=run, name=f"factory-issue-{issue_number}", daemon=True).start()
    return True


def _dispatch_k8s_api(issue_number: int) -> bool:
    """Create a Kubernetes Job via the in-cluster API.

    This backend only works inside a Kubernetes pod. K8s mounts a service
    account token automatically; we use it to authenticate against the API
    server without any external credentials or kubeconfig.

    Args:
        issue_number: the GitHub issue number to process.

    Returns:
        True if the Job was created successfully, False on any error.
    """
    import ssl
    import urllib.error
    import urllib.request

    api_url = (
        f"https://kubernetes.default.svc/apis/batch/v1"
        f"/namespaces/{K8S_NAMESPACE}/jobs"
    )
    token_path = "/var/run/secrets/kubernetes.io/serviceaccount/token"
    ca_path = "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"

    try:
        with open(token_path) as f:
            token = f.read().strip()
    except OSError:
        log.error(
            "Could not read service account token at %s — "
            "are you running inside Kubernetes? "
            "For local use, set JOB_COMMAND to a subprocess command instead.",
            token_path,
        )
        return False

    manifest = _build_job_manifest(issue_number)
    body = json.dumps(manifest).encode()

    request = urllib.request.Request(
        api_url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    ssl_context = ssl.create_default_context(cafile=ca_path)

    try:
        with urllib.request.urlopen(request, context=ssl_context) as resp:
            result = json.loads(resp.read())
            log.info("Created K8s Job %s for issue #%d", result["metadata"]["name"], issue_number)
            return True
    except urllib.error.HTTPError as e:
        log.error("K8s API returned %d: %s", e.code, e.read().decode())
        return False
    except Exception as e:
        log.error("Unexpected error calling K8s API: %s", e)
        return False


def _build_job_manifest(issue_number: int) -> dict:
    """Build a Kubernetes Job manifest for one factory run.

    Used only by _dispatch_k8s_api. Each issue gets its own Job with a unique
    name so multiple issues can run at the same time.

    Args:
        issue_number: the GitHub issue number to process.

    Returns:
        A dict representing the K8s Job manifest, ready to POST to the API.
    """
    job_name = f"factory-issue-{issue_number}-{uuid.uuid4().hex[:6]}"

    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": job_name,
            "namespace": K8S_NAMESPACE,
            "labels": {
                "app": "software-factory",
                "trigger": "webhook",
                "issue": str(issue_number),
            },
        },
        "spec": {
            # Keep the pod for 1 hour after finishing so logs remain readable.
            "ttlSecondsAfterFinished": 3600,
            "template": {
                "metadata": {"labels": {"app": "software-factory", "issue": str(issue_number)}},
                "spec": {
                    "restartPolicy": "Never",
                    "imagePullSecrets": [{"name": "github-registry-secret"}],
                    "serviceAccountName": "software-factory",
                    # The PVC that holds the checkout, worktrees and job state.
                    "volumes": [
                        {"name": "state", "persistentVolumeClaim": {"claimName": FACTORY_PVC}},
                    ],
                    "containers": [
                        {
                            "name": "software-factory",
                            "image": FACTORY_IMAGE,
                            "imagePullPolicy": "Always",
                            # The entrypoint script clones or updates the repo on the
                            # PVC (under a lock) and then runs "factory run <issue>".
                            # It is the same script the CronJob uses. We call it
                            # through `sh` so it works even if the executable bit
                            # was lost when the file was copied.
                            "command": [
                                "sh",
                                "/app/plugins/software-factory/bin/factory-entrypoint",
                                "run",
                                str(issue_number),
                            ],
                            # Same mounts as the CronJob. Job state and worktrees
                            # must survive between runs: one run may stop at
                            # "waiting for approval" and the next one continues.
                            "volumeMounts": [
                                {"name": "state", "subPath": "repo", "mountPath": "/workspace/repo"},
                                {"name": "state", "subPath": "repo-factory", "mountPath": "/workspace/repo-factory"},
                            ],
                            "env": [
                                {
                                    "name": "ANTHROPIC_AUTH_TOKEN",
                                    "valueFrom": {"secretKeyRef": {
                                        "name": "software-factory-secret",
                                        "key": "ANTHROPIC_AUTH_TOKEN",
                                    }},
                                },
                                {
                                    "name": "GH_TOKEN",
                                    "valueFrom": {"secretKeyRef": {
                                        "name": "software-factory-secret",
                                        "key": "GH_TOKEN",
                                    }},
                                },
                                {
                                    "name": "TELEGRAM_BOT_TOKEN",
                                    "valueFrom": {"secretKeyRef": {
                                        "name": "software-factory-secret",
                                        "key": "TELEGRAM_BOT_TOKEN",
                                        # optional=True means the Job still starts when the
                                        # secret key is missing (e.g. Telegram not configured).
                                        "optional": True,
                                    }},
                                },
                                {
                                    "name": "TELEGRAM_CHAT_ID",
                                    "valueFrom": {"secretKeyRef": {
                                        "name": "software-factory-secret",
                                        "key": "TELEGRAM_CHAT_ID",
                                        "optional": True,
                                    }},
                                },
                                {"name": "TARGET_REPO", "value": TARGET_REPO},
                            ],
                            "resources": {
                                "requests": {"memory": "256Mi", "cpu": "100m"},
                                "limits": {"memory": "1Gi", "cpu": "500m"},
                            },
                        }
                    ],
                },
            },
        },
    }


# ---------------------------------------------------------------------------
# HTTP request handler
# ---------------------------------------------------------------------------

class WebhookHandler(BaseHTTPRequestHandler):
    """Handle incoming GitHub webhook POST requests.

    Every request goes through this sequence:
      1. Read the raw body (needed for signature verification).
      2. Verify the HMAC-SHA256 signature — reject with 401 if invalid.
      3. Check event type — only process "issues" events.
      4. Check action and label — only act on "labeled" + one of TRIGGER_LABELS
         (factory, factory:approved, factory:answered, factory:revise,
         factory:changes-requested).
      5. Dispatch the factory job via dispatch_job().
    """

    def do_POST(self) -> None:
        """Handle a POST request from GitHub."""
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length)

        # Verify the signature first — before parsing anything.
        signature = self.headers.get("X-Hub-Signature-256", "")
        if not verify_signature(raw_body, signature):
            log.warning("Invalid signature from %s - rejecting", self.client_address)
            self._respond(401, "Invalid signature")
            return

        event = self.headers.get("X-GitHub-Event", "")
        if event != "issues":
            self._respond(200, "Ignored")
            return

        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            log.error("Could not parse webhook payload")
            self._respond(400, "Invalid JSON")
            return

        action = payload.get("action", "")
        label = payload.get("label", {}).get("name", "")
        issue_number = payload.get("issue", {}).get("number")

        # Only "labeled" events with one of the human trigger labels count.
        if action != "labeled" or label not in TRIGGER_LABELS:
            self._respond(200, "Ignored")
            return

        if not issue_number:
            log.error("No issue number in payload")
            self._respond(400, "Missing issue number")
            return

        log.info(
            "Factory trigger for issue #%d (label %s) via %s",
            issue_number, label, JOB_COMMAND,
        )

        if dispatch_job(issue_number):
            self._respond(200, f"Dispatched factory for issue #{issue_number}")
        else:
            self._respond(500, "Failed to dispatch factory job")

    def do_GET(self) -> None:
        """Health check endpoint for K8s liveness and readiness probes."""
        if self.path == "/health":
            self._respond(200, "OK")
        else:
            self._respond(404, "Not found")

    def _respond(self, status: int, message: str) -> None:
        """Send a plain-text HTTP response."""
        body = message.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        """Route the built-in access log through the Python logger."""
        log.info(fmt, *args)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if not WEBHOOK_SECRET:
        log.warning("WEBHOOK_SECRET is not set - all requests will be rejected")
    if not TARGET_REPO:
        log.warning("TARGET_REPO is not set - Jobs will have no target repo")

    log.info("Job dispatch mode: %s", JOB_COMMAND)

    server = HTTPServer(("0.0.0.0", PORT), WebhookHandler)
    log.info("Webhook receiver listening on port %d", PORT)
    server.serve_forever()
