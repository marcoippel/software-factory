# Plan: Scores section in the dashboard (issue #28)

Files touched:
- `plugins/software-factory/dashboard/dashboard.py` (listing, new endpoint, route, comments)
- `plugins/software-factory/dashboard/dashboard.html` (Scores section, generic open/close, comments)
- `tests/dashboard-render.js`, `tests/e2e.py`
- `README.md` (one sentence in the dashboard paragraph, line ~70)
Not touched: `bin/factory`, `factory/**`, Dockerfiles, workflows.

## 1. Server (`dashboard.py`)
- New constants next to `DASH_LOG`, with comments: `DASH_SCORE = re.compile(r"[a-z0-9-]+\.md")`,
  `DASH_LABEL_HEAD = 4096` (bytes read to find the label), `DASH_LABEL_MAX = 40` (chars shown).
- Refactor the safe-path part of `dash_log` into one helper
  `_dash_child(d, sub, pattern, name) -> pathlib.Path`: pattern check, resolve, `p.parent ==
  (d/sub).resolve()` and `p.is_relative_to(jobs.resolve())`, else `DashError(400)`. Returns the
  path (may not exist). `dash_log` keeps its exact behaviour (tail cut) and uses the helper.
- `dash_scores_list(jobs, d) -> list[dict]`: when `d/"scores"` is a dir, for every entry whose name
  matches `DASH_SCORE`: run `_dash_child` (skip on DashError — a symlink outside is simply not
  listed), skip if not `is_file()`, read the first `DASH_LABEL_HEAD` bytes (decode `replace`),
  `label = _field(head, "LABEL")`, cut to `DASH_LABEL_MAX`. Wrap each read in `try/except OSError`
  → label `None` (one bad file must not break the panel). Sorted by name.
- `dash_detail` adds `"scores": dash_scores_list(...)`; update its docstring.
- `dash_score(jobs, jid, name) -> str`: `_dash_child(d, "scores", DASH_SCORE, name)`; not a file →
  404; read the first `DASH_LOG_CAP` bytes; if size is bigger, append
  `\n[score file is N bytes; showing only the first M bytes]`.
- `do_GET`: route `len(parts) == 5 and parts[3] == "scores"` → `dash_score`, `text/plain`.
  Update the handler's route list docstring and the module docstring/safety paragraph.

## 2. Page (`dashboard.html`)
- Generalise the open-state: `openLogs` becomes `openItems`: job id → Map(key → entry) where
  key is `"logs/" + name` or `"scores/" + name`. The key doubles as the URL tail
  (`/api/jobs/<id>/<key>` with the name `encodeURIComponent`-ed), so one function serves both.
- `toggleLog(id, name)` → `toggleItem(id, kind, name)`; first view: `kind === "scores"` →
  `"preview"`, else `looksLikeMarkdown(text)` as today. Keep the stale-fetch guard.
- `logView(entry)` → `textView(entry)` (unchanged body, generic name).
- `renderDetail`: build `scores` like `logs`: per item a row `div` with button
  (`class: "score"`, `aria-expanded`, text `show score <slug>` / `hide score <slug>`) and a
  `span.label` holding `item.label || "no label"` (text only), then `textView(entry)` when open.
  Empty → `el("p", {class: "note"}, "no scores yet")`. Insert `el("h3", {}, "Scores"), ...scores`
  between Rounds and Logs. Small CSS for `.label` (muted badge); no `text-transform`.
- Update the reading guide (steps 6/7), the `openItems` comment and the `renderDetail`,
  `toggleItem`, `textView`, `loadDetail` docstrings. No comment may still talk only about logs
  where it now means both.

## 3. Tests
`tests/dashboard-render.js`:
- `WITH` job gets `scores: [{name: "job-quality.md", slug: "job-quality", label: "good"},
  {name: "spec-quality.md", slug: "spec-quality", label: null}]`; `WITHOUT` gets `scores: []`.
- Fake fetch answers `/api/jobs/001-with/scores/job-quality.md` with markdown containing
  `LABEL: good`, a heading, `<script>`, `<img onerror>` and a `javascript:` link.
- Snapshot adds `scoreButtons`, `scoreLabels`, and `h3` order; scenario: render → Scores between
  Rounds and Logs, labels visible, "no scores yet" for WITHOUT → click score → `hide score`,
  Preview, fetched URL right → redraw → still open → Raw → close.
- Existing log assertions must keep passing (log behaviour unchanged).

`tests/e2e.py`:
- `test_dashboard_render`: assert the new snapshot fields (`ok …` lines); update docstring.
- `test_dashboard`: in the test job create `scores/job-quality.md` (`LABEL: good` + text),
  `scores/spec-quality.md`, a non-matching `scores/Notes.txt`, and a symlink
  `scores/evil.md` → a file outside `factory/jobs` (skip the symlink part with a note when
  `os.symlink` fails, e.g. Windows without rights). Check: detail lists exactly the two good
  items with labels; `evil.md` not listed; GET score → 200 text; `..%2F..%2Fjob.json`, `..%5C…`,
  `%2Fetc%2Fpasswd`, `Notes.txt`, `evil.md` → 400; `nope.md` → 404; a 2 MB+ file is cut with the
  note; a job without `scores/` → `scores == []`; POST still not allowed.

## Risks
- Path/symlink escape (main risk): one shared `_dash_child` for logs and scores, applied BEFORE any
  read (also for the label), plus tests.
- XSS via score text or label: label is a text node; body uses the #26 renderer; CSP unchanged.
- Refactoring `dash_log` could change its behaviour: existing log tests guard it.
- Renaming `openLogs`/`toggleLog` may break the render test's hooks: update the test in the same task.
