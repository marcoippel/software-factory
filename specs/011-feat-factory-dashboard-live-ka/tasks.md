# Tasks: `factory dashboard`

Do them in order. Every task keeps `python factory/checks.py` and `py tests/e2e.py` green.
All new code gets "Jip and Janneke" English comments and docstrings (see CLAUDE.md).

1. **Read helpers** in `bin/factory`, new section "dashboard" before "commands":
   `DashError`, the id and log-name regexes, `dash_job_dir`, `dash_load`, `dash_jobs`,
   `dash_detail`, `dash_log` (spec FR3, FR4, FR5, FR6; plan point 3 and 4).
2. **HTTP handler** `DashboardHandler(BaseHTTPRequestHandler)`: route `/`, `/api/jobs`,
   `/api/jobs/<id>`, `/api/jobs/<id>/logs/<name>`; split the path before decoding;
   loopback Host check; `_send` helper with the security headers; JSON errors; short
   `log_message` (FR6, FR7, FR8).
3. **Command** `cmd_dashboard` and the `dashboard` subparser (`--port`, `--host`); load the HTML
   once; print the URL; clean Ctrl+C (FR1, FR2).
4. **Docstring update** at the top of `bin/factory`: add the command and the new section to the
   reading guide.
5. **Page** `plugins/software-factory/dashboard/dashboard.html`: header with last-update time,
   board with all state columns (plus "other"), cards, detail sidebar with timeline, rounds and
   "show log", 10-second polling, offline indicator, text-only rendering, PR href check (FR9).
6. **e2e test** in `tests/e2e.py`: start `factory dashboard --port 0` in the test project; check
   `/` (HTML, CSP header), `/api/jobs` (3 jobs, the 12 states, right fields), `/api/jobs/001-…`
   (history, rounds with gate and reviews, logs list), one log fetch (text starts with `exit`),
   and that `..`, `%2e%2e`, `%2F`, `%5C`, an absolute path and an unknown id give 400 or 404;
   also a wrong `Host` header gives 400. Always terminate the process.
7. **README**: add `factory dashboard` to the usage list and a "Dashboard" section with the
   options, the `kubectl port-forward` example, and the no-login warning for `--host 0.0.0.0`.
8. **Manual check**: run `factory dashboard` against a project with jobs, open the page, click a
   card and a log, wait one poll, press Ctrl+C. Note the result in the build report.
