# Tasks: Scores section in the dashboard (issue #28)

Do them in order. All new or changed code gets English "Jip and Janneke" comments and docstrings
(CLAUDE.md). Never touch `factory/**`, `.github/workflows/*`, `Dockerfile`, `requirements*.txt`.

1. **Server helper**: add `_dash_child()` in `dashboard.py` and make `dash_log()` use it with no
   behaviour change. Run `python3 tests/e2e.py` (log tests still pass).
2. **Server scores**: add `DASH_SCORE`, `DASH_LABEL_HEAD`, `DASH_LABEL_MAX`,
   `dash_scores_list()`, `dash_score()`; add `scores` to `dash_detail()`; add the route in
   `do_GET` (plan §1). Update module, handler and function docstrings.
3. **Page state**: `openLogs` → `openItems` keyed `"logs/<name>"` / `"scores/<name>"`,
   `toggleLog` → `toggleItem(id, kind, name)`, `logView` → `textView` (plan §2).
4. **Page Scores section**: in `renderDetail`, the Scores heading between Rounds and Logs, a
   toggle button and label badge per score, "no scores yet"; CSS for the badge.
5. **Stale comments** in `dashboard.html`: reading guide, safety paragraph, `openItems`, and the
   docstrings of `loadDetail`, `renderDetail`, `toggleItem`, `textView`.
6. **Render test** `tests/dashboard-render.js`: score fixtures, fake fetch for scores, snapshot
   fields and click scenario (plan §3); update header and reading guide.
7. **e2e** `tests/e2e.py`: extend `test_dashboard_render` and `test_dashboard` (API list, text,
   refusals incl. symlink outside `factory/jobs`, 2 MB cut, no-scores job); update docstrings.
8. **README** line ~70: one sentence that the panel also shows each scorer's explanation with its label.
9. **Verify**: `python3 tests/e2e.py` and `python factory/checks.py` pass; render checks print `ok`
   where node exists; `grep -n innerHTML` on the page finds only comments.
