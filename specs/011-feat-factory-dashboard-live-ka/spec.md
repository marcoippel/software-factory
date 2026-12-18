# Spec: `factory dashboard`, a live, read-only Kanban view of jobs

Job: 011-feat-factory-dashboard-live-ka · Issue #11 · Intake: ACCEPT, risk medium, surfaces ui, api

## What and why

The factory keeps all job state on disk under `factory/jobs/<id>/`: `job.json`, the logs, the
review files and the build results. Today you can only see it with `factory status` (one line
per job) or by opening files by hand. That makes it hard to tell where a job is stuck and why.

We add a `factory dashboard` command. It starts a small web server, built only on the Python
standard library. The server shows every job as a card on a Kanban board, one column per state.
Click a card to see its history, the result of each round and the raw agent logs.

The dashboard only reads. It never writes job files and has no buttons that change anything.

## Users and situations

- A developer runs it on a laptop next to `factory run` and opens `http://127.0.0.1:8000`.
- An operator runs it inside the factory's Kubernetes pod and reaches it with
  `kubectl port-forward -n software-factory <pod> 8000:8000`.

## Functional requirements

FR1. `factory dashboard [--port 8000] [--host 127.0.0.1]` starts an HTTP server. On start it
prints one line with the URL it serves (`dashboard: http://<host>:<port>/`). It runs until you
press Ctrl+C, then it closes the socket and exits with code 0 and no traceback.
`--port 0` means "any free port". The printed line then shows the real port (the tests use this).

FR2. `GET /` returns the HTML page (one file with embedded CSS and JS).

FR3. `GET /api/jobs` returns JSON:
`{"states": [...all states in state-machine order...], "generated": "<UTC ISO time>", "jobs": [...]}`.
Each job has `id`, `issue`, `title`, `state`, `risk`, `round` and `pr` (a URL or null).
A job folder whose `job.json` is missing or is not valid JSON is skipped. It never breaks the list.

FR4. `GET /api/jobs/<id>` returns JSON for one job: the same fields as in FR3, plus:
- `history`: the list from `job.json` (`at`, `from`, `to`, `note`).
- `rounds`: one entry per `round-<n>/` folder, sorted by n. Each entry holds `round`, `build`
  (the text of `build.md` or null), `gate` (the VERDICT of `checks.md`, or null) and `reviews`
  (a map from role to `PASS`, `CHANGES` or `unknown`, taken from each `review-<role>.md`).
- `logs`: the names of the files in `logs/` (for example `builder-round1.log`).
- `has_spec`: true when `spec.md` exists.

FR5. `GET /api/jobs/<id>/logs/<name>` returns the raw log as `text/plain; charset=utf-8`.
When the log is larger than 2 MB, only the last 2 MB are sent, with a one-line note on top.

FR6. Input safety: the job id must match `^[0-9]+-[a-z0-9-]+$` and must name an existing folder
directly under `factory/jobs`. The log name must match `^[a-z0-9-]+-round[0-9]+\.log$` and
must be an existing file in that job's `logs/` folder. Every path is resolved and must still sit
inside `factory/jobs`. Bad input returns 400; a valid name that does not exist returns 404.
An unknown URL returns 404. Only GET is supported. Other methods get the standard error from
`http.server` (501).

FR7. When the server listens on a loopback address (127.0.0.1, ::1 or localhost), it only
answers requests whose `Host` header is `localhost`, `127.0.0.1` or `[::1]` (any port). Other
requests get 400. This blocks a web page in your browser from reading the dashboard through a
trick DNS name (DNS rebinding). `kubectl port-forward` sends `Host: localhost:<port>`, so it
still works.

FR8. Every response sets `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.
The HTML page also sets a Content-Security-Policy that only allows its own inline script and
style, and `fetch` calls to the same origin.

FR9. The page:
- shows one column for every state in `states`, in that order, also when the column is empty.
  A job with a state that is not in the list goes into an extra "other" column at the end.
- shows a card per job with the issue number, title, a risk badge (low, medium, high), the
  round and the PR link.
- polls `/api/jobs` every 10 seconds and shows "last update hh:mm:ss". If a poll fails, it shows
  "offline" and tries again on the next tick.
- opens a side panel when you click a card. The panel shows the title, state, risk, the PR link,
  the timeline (from → to, time, note), the rounds (build summary, gate verdict, reviewer
  verdicts) and a "show log" button per log. The button loads the log into a scrollable `<pre>`.
- renders all job text (titles, notes, build text, logs) with `textContent` or text nodes,
  never with `innerHTML`. A PR link only becomes a clickable link when it starts with
  `https://` or `http://`.

## Acceptance criteria

AC1. `factory dashboard` starts without error in a repo that has jobs, and stops cleanly on Ctrl+C.
AC2. `GET /api/jobs` lists every job with id, issue, title, state, risk, round and pr, plus `states`.
AC3. `GET /api/jobs/<id>` returns history, rounds (build, gate, reviews) and the list of logs.
AC4. `GET /api/jobs/<id>/logs/<name>` returns the raw log text.
AC5. An unknown job id, or `..`, `%2F`, backslashes or absolute paths in the id or log name,
     return 400 or 404 and never read a file outside `factory/jobs`.
AC6. The page shows every state as a column (empty ones too), cards with the required fields,
     a detail panel with the timeline and "show log", and it refreshes itself every 10 seconds.
AC7. Job text is shown as text, never as HTML.
AC8. No new pip dependencies. The server uses only the standard library.
AC9. `tests/e2e.py` starts the dashboard on a free port, checks `/`, `/api/jobs`,
     `/api/jobs/<id>`, a log fetch and the rejection of traversal attempts, and passes.
AC10. `README.md` documents the command, `--host`/`--port`, `kubectl port-forward` and the
      warning that there is no login.

## Assumptions (nobody was available to ask; decided from the issue, intake and code)

A1. **Default host is `127.0.0.1`, not `0.0.0.0`.** The intake asked us to consider this.
    `kubectl port-forward` connects to the pod's own loopback address, so the K8s path in the
    issue still works. `--host 0.0.0.0` stays possible, and the README warns that there is no login.
A2. **Columns are all twelve states from `TRANSITIONS`**, in its order: new, intake, needs_info,
    spec, spec_review, build, gate, review, ready, needs_human, rejected, failed. The issue list
    leaves out `needs_info` and `rejected`, but a job in those states would otherwise be invisible.
    The server sends the list, so the page never keeps its own copy that could drift.
A3. **Reviewer verdicts are shown, the full review text is not.** The issue asks for
    "PASS/CHANGES per role". Viewing the review bodies and `spec.md` content is not required.
A4. **The HTML file lives at `plugins/software-factory/dashboard/dashboard.html`** and is found
    through `PLUGIN`. The Dockerfile already copies the whole plugin folder, so the image needs
    no change (and the Dockerfile is protected anyway).
A5. **The dashboard needs `factory/factory.yaml`**, like every other command, because it reuses
    `Ctx`. A repo with jobs always has it.
A6. **Logs are capped at the last 2 MB** per request, so one huge log cannot freeze the browser.
A7. **Gate verdict and review verdicts are read with the existing `field()` helper**, the same
    way the orchestrator reads them.

## Out of scope

Login or tokens, HTTPS, websockets or server-sent events, any write action (retry, approve,
re-run, delete), showing prompts, comments, scores or spec content, changes to the Dockerfile,
Kubernetes manifests, CI workflows or `factory/**`.
