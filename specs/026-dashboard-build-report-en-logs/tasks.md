# Tasks: markdown build report and closable logs (issue #26)

Do them in order. All new or changed code gets English "Jip and Janneke" comments and docstrings
(CLAUDE.md). Never touch `factory/**`, `.github/workflows/*`, `Dockerfile`, `requirements*.txt`.

1. **Renderer** in `dashboard.html`: `isHttpUrl()`, `mdInline()`, `mdBlocks()`/`renderMarkdown()`
   and `looksLikeMarkdown()` (plan §1, §3). Make `prLink()` use `isHttpUrl()`. Add `.md` CSS.
   Comment the safety rules and the magic number 200.
2. **Rounds**: render `r.build` with `renderMarkdown` in a `div.md` (plan §2).
3. **Logs**: change `openLogs` to hold entries `{text, error, mode}`; replace `showLog` with
   `toggleLog`; add `logView` with Preview/Raw buttons (`aria-pressed`) and the show/hide button text
   (`aria-expanded`) (plan §3). Guard against stale fetches by writing only into the captured entry.
4. **Stale comments**: update the file header (reading guide, safety paragraph now mentions the
   markdown renderer and its http(s)-only links), the `openLogs` comment, the `loadDetail()`
   docstring and the `renderDetail()` docstring. No comment may still say logs are a kept `<pre>`.
5. **Render test** `tests/dashboard-render.js`: markdown build report fixture, second (markdown) log,
   per-name fake fetch, richer `snapshot()`, and the click scenario from plan §4. Update its header
   and reading guide.
6. **e2e** `tests/e2e.py`: extend `test_dashboard_render` for AC1–AC6 (and fix the after-click button
   expectation); add the `<script src` / `<link` check in `test_dashboard` (AC7); update docstrings.
7. **README** line ~70: one sentence on markdown build summary and Preview/Raw logs.
8. **Verify**: `python3 tests/e2e.py` and `python factory/checks.py` pass, the render checks print
   `ok` (not `skip`) where node exists, and `grep -n innerHTML` on the page finds only comments.
