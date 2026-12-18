# Tasks: dashboard Rounds/Logs fix (issue #20)

Do them in order. Each task keeps `python factory/checks.py` / `python3 tests/e2e.py` green
(except task 2, which is expected to fail against the unfixed page until task 3 — do 2 and 3 in
the same round). All new/changed code gets Jip-and-Janneke English comments (CLAUDE.md).

1. **Test helper** `tests/dashboard-render.js`: fake DOM + `vm` context + two fixtures, print JSON
   (plan §2). File-level comment with reading guide; docstring per function.
2. **e2e wiring**: add `test_dashboard_render()` to `tests/e2e.py` with all assertions from the
   spec's acceptance criteria and the "node not found" skip; call it after `test_dashboard(proj)`;
   update the module docstring. Confirm it FAILS on the current page (shows `[object `).
3. **Fix `renderDetail`**: spread `...rounds` and `...logs` into `replaceChildren`, with a "why" comment.
4. **Fix metadata line**: wrap text parts of the detail meta line in `<span>`s; same for
   `"round " + job.round` in `card()`. Comment why (flex gap and text runs).
5. **Verify**: `python3 tests/e2e.py` and `python factory/checks.py` pass; render test prints `ok`
   lines (not `skip`) where node is available; no `.innerHTML` in the page.
