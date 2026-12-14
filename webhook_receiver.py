#!/usr/bin/env python3
"""webhook_receiver.py - GitHub webhook receiver for the software factory.

What does this do?
  GitHub sends a POST request to this service whenever something happens in a
  repo that has the webhook configured. This service checks whether the event
  is an issue being labelled "factory", and if so, spawns a Kubernetes Job to
  run the factory for that specific issue.

Security model:
  Every request must carry a valid X-Hub-Signature-256 header. GitHub computes
  this as HMAC-SHA256 over the raw request body, using the shared secret you
  set when configuring the webhook. We verify it before doing anything else.
  Requests without a valid signature are rejected with HTTP 401.

How to read this file (top to bottom):
  1. Imports and constants
  2. verify_signature() - HMAC check
  3. build_job_manifest() - constructs the K8s Job for one issue
  4. create_k8s_job() - submits the Job to the cluster via the K8s API
  5. handle_webhook() - main request handler
  6. Main entry point
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

# ---------------------------------------------------------------------------
# Configuration - all values come from environment variables injected by K8s.
# ---------------------------------------------------------------------------

# WEBHOOK_SECRET: the shared secret you set in the GitHub webhook settings.
# Used to verify that every incoming request really comes from GitHub.
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")

# FACTORY_IMAGE: the container image to run for each factory job.
# Should match what ArgoCD deploys, e.g. ghcr.io/marcoippel/software-factory:latest
FACTORY_IMAGE = os.environ.get("FACTORY_IMAGE", "ghcr.io/marcoippel/software-factory:latest")

# TARGET_REPO: the GitHub repo the factory will operate on, e.g. "marcoippel/viskalender".
TARGET_REPO = os.environ.get("TARGET_REPO", "")

# FACTORY_LABEL: the issue label that triggers a factory run.
FACTORY_LABEL = os.environ.get("FACTORY_LABEL", "factory")

# K8S_NAMESPACE: the namespace where factory Jobs are created.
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

    GitHub computes: sha256=HMAC(secret, raw_body) and puts it in the header
    X-Hub-Signature-256. We compute the same thing and compare with
    hmac.compare_digest(), which takes constant time and prevents timing attacks
    (an attacker cannot figure out the secret by measuring how long the check takes).

    Args:
        payload: the raw (undecoded) request body bytes.
        signature_header: the value of the X-Hub-Signature-256 header.

    Returns:
        True if valid, False if the signature is missing or wrong.
    """
    if not WEBHOOK_SECRET:
        # Fail closed: if no secret is configured, reject everything.
        # This prevents an accidentally unconfigured receiver from accepting anything.
        log.error("WEBHOOK_SECRET is not set - rejecting all requests")
        return False

    if not signature_header or not signature_header.startswith("sha256="):
        return False

    expected = "sha256=" + hmac.new(
        WEBHOOK_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()

    # compare_digest prevents timing attacks by always taking the same amount
    # of time, regardless of where the strings differ.
    return hmac.compare_digest(expected, signature_header)


# ---------------------------------------------------------------------------
# Kubernetes Job builder
# ---------------------------------------------------------------------------

def build_job_manifest(issue_number: int) -> dict:
    """Build a Kubernetes Job manifest for one factory run.

    Each issue gets its own Job with a unique name so multiple issues can be
    processed at the same time (up to K8s scheduling limits). The Job runs the
    same factory image as the CronJob, but passes the specific issue number so
    the factory only processes that one issue instead of scanning for all open ones.

    Args:
        issue_number: the GitHub issue number to process.

    Returns:
        A dict representing the K8s Job manifest (ready to POST to the API).
    """
    # Add a short random suffix so two webhooks for the same issue don't clash.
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
            # Clean up the pod 1 hour after it finishes so logs stay readable
            # for a while but the namespace does not fill up with old pods.
            "ttlSecondsAfterFinished": 3600,
            "template": {
                "metadata": {
                    "labels": {
                        "app": "software-factory",
                        "issue": str(issue_number),
                    }
                },
                "spec": {
                    "restartPolicy": "Never",
                    "imagePullSecrets": [{"name": "github-registry-secret"}],
                    "serviceAccountName": "software-factory",
                    "containers": [
                        {
                            "name": "software-factory",
                            "image": FACTORY_IMAGE,
                            "imagePullPolicy": "Always",
                            # Pass the specific issue number so the factory
                            # only processes this one issue, not all open ones.
                            "command": [
                                "python3",
                                "/app/plugins/software-factory/bin/factory",
                                "run",
                                str(issue_number),
                            ],
                            "env": [
                                {
                                    "name": "ANTHROPIC_AUTH_TOKEN",
                                    "valueFrom": {
                                        "secretKeyRef": {
                                            "name": "software-factory-secret",
                                            "key": "ANTHROPIC_AUTH_TOKEN",
                                        }
                                    },
                                },
                                {
                                    "name": "GH_TOKEN",
                                    "valueFrom": {
                                        "secretKeyRef": {
                                            "name": "software-factory-secret",
                                            "key": "GH_TOKEN",
                                        }
                                    },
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
# Kubernetes API client (in-cluster, using the mounted service account token)
# ---------------------------------------------------------------------------

def create_k8s_job(issue_number: int) -> bool:
    """Create a Kubernetes Job for the given issue via the in-cluster K8s API.

    When a container runs inside Kubernetes it automatically gets a service
    account token mounted at /var/run/secrets/kubernetes.io/serviceaccount/.
    We use that token and the internal cluster API endpoint to create the Job,
    so no external kubeconfig or credentials are needed.

    Args:
        issue_number: the GitHub issue number to process.

    Returns:
        True if the Job was created successfully, False on any error.
    """
    import urllib.request
    import ssl

    # The in-cluster API server address is always this fixed service name.
    api_url = (
        f"https://kubernetes.default.svc/apis/batch/v1/namespaces"
        f"/{K8S_NAMESPACE}/jobs"
    )

    # Read the service account token that Kubernetes mounts automatically.
    token_path = "/var/run/secrets/kubernetes.io/serviceaccount/token"
    ca_path = "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"

    try:
        with open(token_path) as f:
            token = f.read().strip()
    except OSError:
        log.error("Could not read service account token at %s", token_path)
        return False

    manifest = build_job_manifest(issue_number)
    body = json.dumps(manifest).encode()

    # Build the HTTPS request with the bearer token and the cluster CA.
    request = urllib.request.Request(
        api_url,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    # Use the cluster's own CA certificate so TLS verification works.
    ssl_context = ssl.create_default_context(cafile=ca_path)

    try:
        with urllib.request.urlopen(request, context=ssl_context) as resp:
            result = json.loads(resp.read())
            log.info("Created Job %s for issue #%d", result["metadata"]["name"], issue_number)
            return True
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        log.error("K8s API returned %d creating Job: %s", e.code, body)
        return False
    except Exception as e:
        log.error("Unexpected error creating Job: %s", e)
        return False


# ---------------------------------------------------------------------------
# HTTP request handler
# ---------------------------------------------------------------------------

class WebhookHandler(BaseHTTPRequestHandler):
    """Handle incoming GitHub webhook POST requests.

    Every request goes through this sequence:
      1. Read the raw body (needed for signature verification).
      2. Verify the HMAC-SHA256 signature - reject if invalid.
      3. Check event type - only process "issues" events.
      4. Check action and label - only act on "labeled" + FACTORY_LABEL.
      5. Create a Kubernetes Job for the issue.
    """

    def do_POST(self) -> None:
        """Handle a POST request from GitHub."""
        # Read the raw body before doing anything else; we need it for the
        # HMAC check and cannot read it again after.
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length)

        # --- Step 1: verify the signature ---
        signature = self.headers.get("X-Hub-Signature-256", "")
        if not verify_signature(raw_body, signature):
            log.warning("Invalid signature from %s - rejecting", self.client_address)
            self._respond(401, "Invalid signature")
            return

        # --- Step 2: check the event type ---
        event = self.headers.get("X-GitHub-Event", "")
        if event != "issues":
            # Not an issue event (could be push, PR, etc.) - ignore silently.
            self._respond(200, "Ignored")
            return

        # --- Step 3: parse the payload ---
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            log.error("Could not parse webhook payload")
            self._respond(400, "Invalid JSON")
            return

        action = payload.get("action", "")
        label = payload.get("label", {}).get("name", "")
        issue_number = payload.get("issue", {}).get("number")

        # Only trigger when the factory label is applied, not on other actions.
        if action != "labeled" or label != FACTORY_LABEL:
            self._respond(200, "Ignored")
            return

        if not issue_number:
            log.error("No issue number in payload")
            self._respond(400, "Missing issue number")
            return

        log.info("Received factory trigger for issue #%d", issue_number)

        # --- Step 4: create the Job ---
        if create_k8s_job(issue_number):
            self._respond(200, f"Job created for issue #{issue_number}")
        else:
            self._respond(500, "Failed to create Job")

    def do_GET(self) -> None:
        """Health check endpoint - used by K8s liveness and readiness probes."""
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

    server = HTTPServer(("0.0.0.0", PORT), WebhookHandler)
    log.info("Webhook receiver listening on port %d", PORT)
    server.serve_forever()
