"""dashboard.py: a small, read-only web page that shows every job on a Kanban board.

This is a program of its own. Start it with:
    python3 dashboard.py [--jobs factory/jobs] [--host 127.0.0.1] [--port 8000]
It is NOT a command of the orchestrator (bin/factory), and the orchestrator does not know it
exists. The two share only one thing: the job files on disk (factory/jobs/<id>/...). We read
them and never write them. That also means a bug in here can never break `factory run`.

It uses only the Python standard library: no pyyaml, no git, nothing to install. That is why
Dockerfile.dashboard can be so small.

How to read this file (top to bottom):
  1. Rules for names from the URL (regexes) and DashError, the "bad request" signal.
  2. Plain read functions: dash_job_dir, dash_load, dash_jobs, dash_detail, dash_log and
     dash_score. They do all the work. The path checks live in two helpers, dash_job_dir (the
     job folder) and _dash_child (one file in logs/ or scores/), so the safety rules sit in one place.
  3. DashboardHandler: the request handler. It routes a URL to a read function and adds headers.
  4. DashboardServer: the server itself (one thread per request).
  5. serve() starts the server and blocks until Ctrl+C. main() reads the command line and calls it.

Safety, in short. There is no login, so anyone who can reach the port can read the jobs.
  - The server listens on 127.0.0.1 by default (only this machine can connect).
  - Every name taken from the URL must match a strict pattern. That already rules out
    "..", "/", "\\", ":" and "%". After that we also resolve the real path and check that it
    still sits inside factory/jobs (belt and braces).
  - File names we LIST (logs, scores) come from the disk, so they pass the very same checks
    before we show them. A symlink in scores/ that points outside is neither listed nor served.
  - On loopback we check the Host header, to block "DNS rebinding" (see _host_ok).
  - The dashboard never writes a file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import http.server
import ipaddress
import json
import os
import pathlib
import re
import signal
import socket
import sys
import urllib.parse


# The columns of the board, in the order of the orchestrator's state machine. We keep our own
# copy because this file may not import the orchestrator. If a state is added to TRANSITIONS in
# bin/factory, add it here too: tests/e2e.py compares the two lists and fails when they differ.
DASH_STATES = ["new", "intake", "needs_info", "spec", "spec_review", "build", "gate", "review",
               "ready", "needs_human", "rejected", "failed"]


def _now() -> str:
    """The current UTC time as text, the same format the orchestrator uses for job history."""
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _field(text: str, key: str) -> str | None:
    """Read a `KEY: value` line from the first 12 lines of an agent's result file.

    This is a small copy of the orchestrator's field(), so we need no import from it.
    Agents put machine-readable answers there (VERDICT). Returns None when it is missing.
    """
    head = "\n".join(text.splitlines()[:12])
    m = re.search(rf"^{key}:\s*(.+?)\s*$", head, re.M | re.I)
    return m.group(1).strip() if m else None


# A job id is the folder name the orchestrator makes: "<issue number>-<slug>", e.g. "011-feat-x".
DASH_ID = re.compile(r"[0-9]+-[a-z0-9-]+")
# A log name is "<role>-round<n>.log", e.g. "builder-round1.log" or "reviewer-code-round2.log".
DASH_LOG = re.compile(r"[a-z0-9-]+-round[0-9]+\.log")
# A round folder is "round-<n>". The group gives us the number, so we can sort 2 before 10.
DASH_ROUND = re.compile(r"round-([0-9]+)")
# We send at most the last 2 MB of a log. A huge log would otherwise freeze the browser tab.
DASH_LOG_CAP = 2 * 1024 * 1024
# A score file is "<scorer slug>.md", e.g. "job-quality.md". The orchestrator writes one per
# scorer (see the scorer step in bin/factory). A custom scorer whose slug has "_" or capitals
# does not match and is simply not shown: we would rather hide a file than loosen the rule.
DASH_SCORE = re.compile(r"[a-z0-9-]+\.md")
# Score files get the same 2 MB cap as logs. But for scores we keep the START of the file,
# because the LABEL line and the reasons are at the top.
DASH_SCORE_CAP = DASH_LOG_CAP
# How many bytes of a score file we read to find its LABEL line for the list. The label is on
# line 1, so 4 KB is plenty, and listing a job never reads a big file in full.
DASH_LABEL_READ = 4096
# The label shown next to a score's name is cut to this many characters. It comes from an AI
# agent, so it could be anything; a long one would only push the layout apart.
DASH_LABEL_MAX = 40
# Host headers we accept when the server listens on loopback (any port may follow).
# "[::1]" has brackets because that is how an IPv6 address is written in a URL.
DASH_HOST_OK = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?", re.I)


class DashError(Exception):
    """A request we refuse on purpose: bad input (400) or something that does not exist (404).

    The handler turns it into a small JSON error. The message is our own fixed text;
    it never repeats what the caller sent, so nothing from the URL is echoed back.
    """

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _dash_read(path: pathlib.Path) -> str | None:
    """Read a text file for the dashboard. Returns None when it is missing or unreadable.

    Bad UTF-8 bytes are replaced, not fatal: an agent's output may contain anything.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def dash_job_dir(jobs: pathlib.Path, jid: str) -> pathlib.Path:
    """Turn a job id from the URL into the job's folder, or raise DashError.

    Two checks, on purpose (defence in depth):
      1. The id must match DASH_ID exactly. fullmatch() is used because "$" in a regex
         also matches just before a trailing newline, and we do not want "x\\n" to pass.
      2. The resolved path (symlinks followed) must be a direct child of the resolved
         jobs folder. So even a symlink inside factory/jobs cannot lead us outside.
    Bad id -> 400. Valid id but no such folder -> 404.
    """
    if not DASH_ID.fullmatch(jid):
        raise DashError(400, "invalid job id")
    base = jobs.resolve()
    d = (base / jid).resolve()
    if d.parent != base:
        raise DashError(400, "invalid job id")
    if not d.is_dir():
        raise DashError(404, "no such job")
    return d


def dash_load(path: pathlib.Path) -> dict | None:
    """Read one job.json. Returns None when it is missing, half-written or not a JSON object.

    We do not reuse all_jobs() here: there one broken file stops the whole list. The
    orchestrator may be writing a job.json at the very moment we read it; then we just
    skip that job, and it shows up again on the next poll (10 seconds later).
    """
    text = _dash_read(path)
    if text is None:
        return None
    try:
        job = json.loads(text)
    except ValueError:
        return None
    return job if isinstance(job, dict) else None


def _dash_card(jid: str, job: dict) -> dict:
    """The fields of one job that the board needs (the same set for the list and the detail).

    The id is the folder name, not job["id"]: the folder name is what we checked and what the
    page uses to build the detail URL. A PR value that is not a string becomes None.
    """
    pr = job.get("pr")
    return {"id": jid, "issue": job.get("issue"), "title": str(job.get("title") or ""),
            "state": str(job.get("state") or ""), "risk": str(job.get("risk") or ""),
            "round": job.get("round"), "pr": pr if isinstance(pr, str) and pr else None}


def dash_jobs(jobs: pathlib.Path, states: list) -> dict:
    """The reply of GET /api/jobs: all states (in state-machine order), the time and every job.

    The server sends the list of states, so the page never keeps its own copy that could
    drift from the server (DASH_STATES is that one copy). Folders with a strange name or a
    broken job.json are skipped.
    """
    cards = []   # not called "jobs": that name is the folder we read from
    if jobs.is_dir():
        for d in sorted(jobs.iterdir()):
            if not d.is_dir() or not DASH_ID.fullmatch(d.name):
                continue
            job = dash_load(d / "job.json")
            if job is not None:
                cards.append(_dash_card(d.name, job))
    return {"states": list(states), "generated": _now(), "jobs": cards}


def _dash_child(jobs: pathlib.Path, d: pathlib.Path, sub: str, name: str,
                pattern: re.Pattern, what: str) -> pathlib.Path:
    """Turn a file name into the path of that file directly in the job's `sub` folder.

    In:  the jobs folder, the job folder `d` (already checked by dash_job_dir), the sub
         folder ("logs" or "scores"), the file name, the pattern it must match, and a word
         for the error message ("log" or "score").
    Out: the resolved path of an existing file.
    The same two checks as dash_job_dir, so logs and scores share one set of rules:
      1. The name must fullmatch `pattern`. That rules out "..", "/", "\\" and the like.
      2. The resolved file (symlinks followed) must sit DIRECTLY in the resolved sub folder,
         and inside factory/jobs. So a symlink "x.md -> ../job.json" or "x.md -> /etc/passwd"
         is refused, even though its name looks fine.
    Fails: bad name or a path that leads elsewhere -> DashError 400 "invalid <what> name".
           A valid name but no such file -> DashError 404 "no such <what>".
    """
    if not pattern.fullmatch(name):
        raise DashError(400, f"invalid {what} name")
    folder = (d / sub).resolve()
    p = (folder / name).resolve()
    if p.parent != folder or not p.is_relative_to(jobs.resolve()):
        raise DashError(400, f"invalid {what} name")
    if not p.is_file():
        raise DashError(404, f"no such {what}")
    return p


def _dash_scores(jobs: pathlib.Path, d: pathlib.Path) -> list:
    """The `scores` list of a job's details: one entry per score file the page may show.

    In:  the jobs folder and the (checked) job folder.
    Out: a list of {"name": "job-quality.md", "scorer": "job-quality", "label": "approve" | None},
         sorted by name. No scores/ folder -> an empty list (not an error).
    Every file must pass _dash_child, the same check the score endpoint uses. A file that
    fails (bad name, symlink to outside, a folder) is left out, so every button on the page
    works and nothing outside the job is even mentioned.
    The label is the `LABEL:` line of the file itself (not job.json), read from at most the
    first DASH_LABEL_READ bytes, and only AFTER the path check. Quotes and backticks around
    it are dropped and it is cut to DASH_LABEL_MAX characters. A file we cannot read is skipped.
    """
    if not (d / "scores").is_dir():
        return []
    out = []
    for name in sorted(p.name for p in (d / "scores").iterdir()):
        try:
            p = _dash_child(jobs, d, "scores", name, DASH_SCORE, "score")
            with p.open("rb") as fh:
                head = fh.read(DASH_LABEL_READ).decode("utf-8", errors="replace")
        except (DashError, OSError):
            continue   # refused or unreadable: do not list it
        label = (_field(head, "LABEL") or "").strip("`'\" ")[:DASH_LABEL_MAX] or None
        out.append({"name": name, "scorer": name[:-len(".md")], "label": label})
    return out


def dash_detail(jobs: pathlib.Path, jid: str) -> dict:
    """The reply of GET /api/jobs/<id>: the card fields plus history, rounds, logs, scores
    and has_spec.

    Per round-<n> folder (sorted by number) we give:
      build   the text of build.md (what the builder says it did), or None
      gate    the VERDICT line of checks.md (PASS/FAIL), or None
      reviews {role: PASS | CHANGES | unknown}, from each review-<role>.md
    Verdicts are read with field(), the same way the orchestrator reads them.
    `scores` is the list from _dash_scores (name, scorer and LABEL value per score file).
    Raises DashError for a bad id (400), an unknown job or an unreadable job.json (404).
    """
    d = dash_job_dir(jobs, jid)
    job = dash_load(d / "job.json")
    if job is None:
        raise DashError(404, "job.json missing or unreadable")
    rounds = []
    for rd in d.iterdir():
        m = DASH_ROUND.fullmatch(rd.name)
        if not m or not rd.is_dir():
            continue
        checks = _dash_read(rd / "checks.md")
        reviews = {}
        for p in sorted(rd.glob("review-*.md")):
            v = (_field(_dash_read(p) or "", "VERDICT") or "").upper()
            reviews[p.stem.removeprefix("review-")] = v if v in ("PASS", "CHANGES") else "unknown"
        rounds.append({"round": int(m.group(1)), "build": _dash_read(rd / "build.md"),
                       "gate": _field(checks, "VERDICT") if checks is not None else None,
                       "reviews": reviews})
    rounds.sort(key=lambda r: r["round"])
    logs_dir = d / "logs"
    # Only list logs whose name the log endpoint accepts, so every "show log" button works.
    logs = sorted(p.name for p in logs_dir.iterdir() if p.is_file() and DASH_LOG.fullmatch(p.name)) \
        if logs_dir.is_dir() else []
    history = job.get("history")
    return {**_dash_card(d.name, job), "history": history if isinstance(history, list) else [],
            "rounds": rounds, "logs": logs, "scores": _dash_scores(jobs, d),
            "has_spec": (d / "spec.md").is_file()}


def dash_log(jobs: pathlib.Path, jid: str, name: str) -> str:
    """The reply of GET /api/jobs/<id>/logs/<name>: the raw log text, at most the last 2 MB.

    The path checks are in _dash_child: the name must match DASH_LOG, and the resolved file
    must sit directly in the job's logs/ folder (and so inside factory/jobs).
    When the log is bigger than DASH_LOG_CAP, a one-line note on top says it was cut.
    We keep the END of a log, because that is where a run failed.
    Bad name -> 400. Valid name but no such file -> 404.
    """
    d = dash_job_dir(jobs, jid)
    p = _dash_child(jobs, d, "logs", name, DASH_LOG, "log")
    with p.open("rb") as fh:
        size = fh.seek(0, os.SEEK_END)   # seek to the end returns the file size
        start = max(0, size - DASH_LOG_CAP)
        fh.seek(start)
        data = fh.read(DASH_LOG_CAP)
    # The cut may land in the middle of a UTF-8 character; errors="replace" makes that one "?" sign.
    text = data.decode("utf-8", errors="replace")
    if start:
        text = f"[log is {size} bytes; showing only the last {DASH_LOG_CAP} bytes]\n" + text
    return text


def dash_score(jobs: pathlib.Path, jid: str, name: str) -> str:
    """The reply of GET /api/jobs/<id>/scores/<name>: a scorer's explanation, as raw text.

    The path checks are in _dash_child: the name must match DASH_SCORE, and the resolved
    file must sit directly in the job's scores/ folder (and so inside factory/jobs).
    Unlike a log, we keep the START of a big file (at most DASH_SCORE_CAP bytes): the LABEL
    line and the reasons are at the top. A one-line note on top says when it was cut.
    Bad name -> 400. Valid name but no such file -> 404.
    """
    d = dash_job_dir(jobs, jid)
    p = _dash_child(jobs, d, "scores", name, DASH_SCORE, "score")
    with p.open("rb") as fh:
        size = fh.seek(0, os.SEEK_END)   # seek to the end returns the file size
        fh.seek(0)
        data = fh.read(DASH_SCORE_CAP)
    # The cut may land in the middle of a UTF-8 character; errors="replace" makes that one "?" sign.
    text = data.decode("utf-8", errors="replace")
    if size > DASH_SCORE_CAP:
        text = f"[score file is {size} bytes; showing only the first {DASH_SCORE_CAP} bytes]\n" + text
    return text


def _is_loopback(host: str) -> bool:
    """Is `host` an address that only this machine can reach (127.x.x.x, ::1 or "localhost")?"""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # a host name we cannot judge: treat it as reachable from outside


class DashboardHandler(http.server.BaseHTTPRequestHandler):
    """Answers the dashboard's HTTP requests. Only GET exists; http.server answers 501 to the rest.

    Routes:
      /                              the page (dashboard.html)
      /api/jobs                      dash_jobs()
      /api/jobs/<id>                 dash_detail()
      /api/jobs/<id>/logs/<name>     dash_log()
      /api/jobs/<id>/scores/<name>   dash_score()
    Anything else is 404. The handler holds no logic of its own beyond routing and headers.
    It finds the jobs folder, the list of states, the page and the loopback flag on self.server
    (set by serve()).
    """

    # Do not advertise the Python version in the Server header.
    server_version = "factory-dashboard"

    def version_string(self) -> str:
        """The Server header: just our name (the default would add "Python/3.x")."""
        return self.server_version

    # The page only needs its own inline script and style, and fetch() to this same server.
    # Everything else (other sites, frames, forms, plugins) is blocked. This is a second
    # line of defence against injected HTML; the first is that the page never uses innerHTML.
    CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
           "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

    def do_GET(self):
        """Route one GET request. Every error becomes a short JSON reply, never a traceback."""
        try:
            if self.server.loopback and not self._host_ok():
                raise DashError(400, "unexpected Host header")
            # Drop the query string (the page adds none, but a browser or proxy might).
            raw = self.path.split("?", 1)[0].split("#", 1)[0]
            if not raw.startswith("/"):
                raise DashError(404, "not found")
            # Split on "/" FIRST and decode each part afterwards. Then "%2F" turns into a "/"
            # inside one part (which the name check rejects), instead of an extra path step.
            parts = [urllib.parse.unquote(p) for p in raw.split("/")[1:]]
            if parts == [""]:
                self._send(200, self.server.page, "text/html; charset=utf-8", {"Content-Security-Policy": self.CSP})
            elif parts == ["api", "jobs"]:
                self._json(200, dash_jobs(self.server.jobs, self.server.states))
            elif len(parts) == 3 and parts[:2] == ["api", "jobs"]:
                self._json(200, dash_detail(self.server.jobs, parts[2]))
            elif len(parts) == 5 and parts[:2] == ["api", "jobs"] and parts[3] == "logs":
                text = dash_log(self.server.jobs, parts[2], parts[4])
                self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")
            elif len(parts) == 5 and parts[:2] == ["api", "jobs"] and parts[3] == "scores":
                # Plain text, like a log. The page renders it as markdown itself, safely.
                text = dash_score(self.server.jobs, parts[2], parts[4])
                self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")
            else:
                raise DashError(404, "not found")
        except DashError as e:
            self._json(e.status, {"error": e.message})
        except Exception as e:  # noqa: BLE001 - a bug must give a 500, not a dropped connection
            print(f"dashboard: internal error: {e!r}", file=sys.stderr)
            self._json(500, {"error": "internal error"})

    def _host_ok(self) -> bool:
        """Is the Host header one of localhost, 127.0.0.1 or [::1] (with any port)?

        Why: a web page on some other site can point its own DNS name at 127.0.0.1
        ("DNS rebinding"). Your browser would then let that page read this dashboard.
        Such a request still carries the other site's name in its Host header, so we refuse it.
        `kubectl port-forward` sends "localhost:<port>", so that path keeps working.
        A missing Host header is refused too (fail closed).
        """
        return bool(DASH_HOST_OK.fullmatch(self.headers.get("Host", "").strip()))

    def _json(self, status: int, data: dict):
        """Send `data` as a JSON reply."""
        self._send(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None):
        """Write one complete reply with the headers every reply needs.

        nosniff: the browser must trust our Content-Type (a log is text, never HTML).
        no-store: job data changes all the time and may be sensitive; do not cache it.
        no-referrer: a click on a PR link does not tell GitHub where you came from.
        """
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A002 - the name is fixed by http.server
        """One short line per request on stderr, so the console of a pod stays readable."""
        sys.stderr.write(f"dashboard: {self.address_string()} {format % args}\n")


class DashboardServer(http.server.ThreadingHTTPServer):
    """The dashboard's web server: one thread per request.

    Threads mean a slow log download does not hold up the 10-second poll.
    daemon_threads=True means Ctrl+C never waits for an open browser connection.
    serve() sets four attributes the handler uses: jobs, states, page and loopback.
    """

    daemon_threads = True
    jobs: pathlib.Path
    states: list
    page: bytes
    loopback: bool

    def handle_error(self, request, client_address):
        """A browser that hangs up mid-reply is normal; print one line instead of a traceback."""
        print(f"dashboard: connection error from {client_address[0]}: {sys.exc_info()[1]!r}", file=sys.stderr)


class DashboardServer6(DashboardServer):
    """The same server for an IPv6 address such as ::1 (the default server only speaks IPv4)."""

    address_family = socket.AF_INET6


def serve(jobs: pathlib.Path, states: list, page_file: pathlib.Path, host: str, port: int) -> None:
    """Serve the board until Ctrl+C. Called by main().

    In:  the jobs folder (factory/jobs), the state names in column order, the HTML page file,
         and where to listen. port 0 means "any free port".
    Out: prints one line "dashboard: http://<host>:<port>/" (with the real port; the tests rely
         on this line). On Ctrl+C it closes the socket and returns normally.
    Fails: exits with a message when the page file is missing or the port cannot be opened.
    """
    if not page_file.is_file():
        sys.exit(f"dashboard page not found: {page_file}")
    # IPv6 addresses contain ":"; they need a server that speaks IPv6.
    cls = DashboardServer6 if ":" in host else DashboardServer
    try:
        server = cls((host, port), DashboardHandler)
    except OSError as e:
        sys.exit(f"dashboard: cannot listen on {host}:{port}: {e}")
    server.jobs = jobs
    server.states = states
    server.page = page_file.read_bytes()   # read once; the page itself holds no job data
    server.loopback = _is_loopback(host)
    real_port = server.server_address[1]   # the real port, also when 0 was asked for
    shown = f"[{host}]" if ":" in host else host
    print(f"dashboard: http://{shown}:{real_port}/", flush=True)
    if not server.loopback:
        print("dashboard: WARNING: not on loopback and there is no login; "
              "anyone who can reach this port can read all jobs and logs", file=sys.stderr, flush=True)
    # On Windows a console Ctrl+Break (and the test's CTRL_BREAK_EVENT) arrives as SIGBREAK,
    # which would kill the process at once. Treat it like Ctrl+C, so we still close cleanly.
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    # In a container this program is process 1, and process 1 ignores SIGTERM unless it has a
    # handler. `docker stop` and Kubernetes send SIGTERM, so without this line they would wait
    # 10 to 30 seconds and then kill us. Treat it like Ctrl+C: stop cleanly, at once.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("dashboard: stopped", flush=True)
    finally:
        server.server_close()


def main() -> None:
    """Read the command line (and environment variables) and start the board.

    Every option can also be set with an environment variable. That is how the container
    image (Dockerfile.dashboard) is configured, with no wrapper script:
      --jobs  / JOBS_DIR        the folder with one sub-folder per job   (default factory/jobs)
      --host  / DASHBOARD_HOST  the address to listen on                  (default 127.0.0.1)
      --port  / DASHBOARD_PORT  the port to listen on, 0 = any free port  (default 8000)
    Exits with a clear message when the jobs folder does not exist: in a container that
    almost always means the volume with the jobs is not mounted.
    """
    ap = argparse.ArgumentParser(description="Read-only web board of the factory jobs.")
    ap.add_argument("--jobs", default=os.environ.get("JOBS_DIR", "factory/jobs"),
                    help="folder that holds the job folders (default factory/jobs)")
    # Loopback by default: only this machine can connect. There is no login (see the README).
    ap.add_argument("--host", default=os.environ.get("DASHBOARD_HOST", "127.0.0.1"),
                    help="address to listen on (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("DASHBOARD_PORT", "8000")),
                    help="port to listen on (0 = any free port)")
    a = ap.parse_args()
    jobs = pathlib.Path(a.jobs)
    if not jobs.is_dir():
        sys.exit(f"dashboard: jobs folder not found: {jobs} (is the volume with the jobs mounted?)")
    # The page sits next to this file, wherever the file is installed.
    serve(jobs, DASH_STATES, pathlib.Path(__file__).with_name("dashboard.html"), a.host, a.port)


if __name__ == "__main__":
    main()
