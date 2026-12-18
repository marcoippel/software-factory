# Tasks: Scores section in the dashboard (issue #28)

Do them in order. All new or changed code gets English "Jip and Janneke" comments and docstrings
(CLAUDE.md). Never touch `factory/**`, `.github/workflows/*`, `Dockerfile`, `requirements*.txt`.

1. **Server helper**: add `_dash_child()` in `dashboard.py` and make `dash_log` use it (no change
   in behaviour). Run `python3 tests/e2e.py` to prove the log checks still pass.
2. **Server scores**: add `DASH_SCORE`, `DASH_LABEL_MAX`, `_dash_scores()`, `dash_score()`, the
   `scores` field in `dash_detail` and the `/api/jobs/<id>/scores/<name>` route (plan §1).
   Update the module reading guide, safety notes and handler docstring.
3. **Page state**: rename `openLogs`/`toggleLog`/`logView` to `openItems`/`toggleItem`/`itemView`
   with a `kind` ("logs" | "scores"); logs keep their current behaviour (plan §2).
4. **Page Scores section**: rows with toggle button, label value, view; `no scores yet`; placed
   between Rounds and Logs; small CSS. Update header comment and docstrings.
5. **Render test**: fixtures, fake fetch for the score URL, snapshot fields and click scenario in
   `tests/dashboard-render.js`; update its header and reading guide (plan §3).
6. **e2e render checks**: new assertions in `test_dashboard_render` (AC1, AC2, AC5 UI).
7. **e2e API checks**: extra score files and symlinks in job 1, listing/fetch/cap/traversal/
   symlink/empty checks in `test_dashboard` (AC1, AC3, AC4, AC5 API); Windows symlink skip.
8. **README** line ~70: one sentence that the panel also shows each scorer's label and explanation.
9. **Verify**: `python3 tests/e2e.py` and `python factory/checks.py` pass; render checks print
   `ok` where node exists; `grep -n innerHTML` on the page finds only comments.
