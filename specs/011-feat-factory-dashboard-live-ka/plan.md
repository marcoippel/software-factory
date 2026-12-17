# Plan: `factory dashboard`

## Key technical choices

1. **Everything server-side stays in `plugins/software-factory/bin/factory`.** The orchestrator
   is one file by design. We add a new section "dashboard" just before "commands", and update
   the module docstring (command list and reading guide).
2. **Standard library only:** `http.server.ThreadingHTTPServer` plus a `BaseHTTPRequestHandler`
   subclass, `urllib.parse` for the path, `json` for the replies. Threading means a slow log
   download does not block the 10-second poll. `daemon_threads = True` so Ctrl+C never waits
   for an open connection.
3. **Split reading from serving.** Plain functions do the work and get the `Ctx`:
   - `dash_job_dir(ctx, jid) -> pathlib.Path | None`: validates the id (regex), resolves the path,
     checks it is a direct child of `ctx.jobs.resolve()` and that it exists. Raises a small
     `DashError(status)` for bad input (400) or a missing job (404).
   - `dash_load(path) -> dict | None`: reads one `job.json`, returns None when unreadable.
     (We do not reuse `all_jobs()`: one broken file would crash the whole list.)
   - `dash_jobs(ctx) -> dict`: the `/api/jobs` reply, with `states = list(TRANSITIONS)`.
   - `dash_detail(ctx, jid) -> dict`: the `/api/jobs/<id>` reply. Rounds come from
     `round-<n>` folders (`^round-([0-9]+)$`), sorted by number. Verdicts are read with `field()`.
   - `dash_log(ctx, jid, name) -> str`: validates the name (regex), resolves it, checks it stays
     inside the job's `logs/` folder, and returns at most the last 2 MB.
   The handler (`DashboardHandler.do_GET`) only routes the URL, calls one of these, and writes
   the reply. This keeps the security checks in one place and easy to test.
4. **Path safety, defence in depth.** First a strict regex on every name taken from the URL
   (this already rejects `..`, `/`, `\`, `:` and `%`). Then resolve the real path and check it
   with `Path.is_relative_to()` against the resolved jobs folder. The URL path is split on `/`
   **before** percent-decoding each part, so `%2F` can never create an extra path step.
5. **Host header check when bound to loopback** (spec FR7), done at the start of `do_GET`.
   The bound host is stored on the server object, so the handler knows whether the check applies.
6. **Security headers** in one helper `_send(status, body, ctype, extra_headers)`:
   `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, and for the HTML page
   `Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'`.
   Errors are sent as small JSON (`{"error": "..."}`) and never echo the raw input path.
7. **Quiet server log:** override `log_message` to print one short line per request to stderr,
   so the console stays readable in a pod.
8. **`cmd_dashboard(args)`**: builds `Ctx(repo_root())`, reads the HTML file once from
   `PLUGIN / "dashboard/dashboard.html"` (exits with a clear message when missing), creates the
   server, prints `dashboard: http://<host>:<port>/` with `flush=True`, then `serve_forever()`
   inside `try/except KeyboardInterrupt`, and `server_close()` in `finally`.
   Subparser: `dashboard --port (int, default 8000) --host (default 127.0.0.1)`.
9. **Frontend:** one file `plugins/software-factory/dashboard/dashboard.html`, vanilla JS.
   A tiny `el(tag, attrs, ...children)` helper builds DOM nodes and always adds text with
   `document.createTextNode`, so `innerHTML` is never used for data. The board is a CSS grid
   with one column per state and horizontal scroll. The detail panel is a right-hand sidebar.
   `setInterval(refresh, 10000)` plus one call on load. When a detail panel is open it is
   refreshed together with the board. PR links pass a `^https?://` check before becoming `href`
   and get `rel="noopener noreferrer"` and `target="_blank"`.
10. **Test:** extend `tests/e2e.py`. After the existing checks, start
    `factory dashboard --port 0` as a subprocess in the test project, read the first stdout line
    for the URL, and use `urllib.request` for the requests. Stop the process in a `finally`.
11. **Docs:** a new "Dashboard" section in `README.md`.

## Files affected

| File | Change |
|------|--------|
| `plugins/software-factory/bin/factory` | new dashboard section, `cmd_dashboard`, subparser, docstring/reading guide |
| `plugins/software-factory/dashboard/dashboard.html` | new: the page (HTML + CSS + JS) |
| `tests/e2e.py` | new dashboard checks at the end |
| `README.md` | new "Dashboard" section, `dashboard` in the usage list |

Not touched: `Dockerfile` (already copies the whole plugin), `factory/**`, `.github/workflows/*`,
`requirements*.txt`.

## Risks and how we handle them

- **Exposure of logs and issue text.** No login. Mitigated by the loopback default, the Host
  check, and a clear README warning for `--host 0.0.0.0`.
- **Path traversal.** Regex allowlist plus resolve-and-contain check; covered by e2e tests.
- **Stored XSS from issue titles or agent output.** Text-only rendering, PR href allowlist and CSP.
- **Reading a file while the orchestrator writes it.** A half-written `job.json` fails to parse;
  it is skipped this time and shows up on the next poll. Logs are written in one go at the end
  of an agent run.
- **Windows paths in the e2e test.** Use `pathlib` only; `--port 0` avoids port races.
