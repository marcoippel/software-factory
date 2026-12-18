# Plan: Scores section in the dashboard (issue #28)

Files touched:
- `plugins/software-factory/dashboard/dashboard.py` (pattern, list in detail, new endpoint, route)
- `plugins/software-factory/dashboard/dashboard.html` (Scores section; generalise the log toggle)
- `tests/dashboard-render.js` (fixtures, fake fetch, snapshot, clicks)
- `tests/e2e.py` (`test_dashboard_render` and `test_dashboard`)
- `README.md` line ~70: one sentence. Nothing else.

No CSP change. No change to `bin/factory`.

## 1. Server (`dashboard.py`)
- New constants next to `DASH_LOG`:
  `DASH_SCORE = re.compile(r"[a-z0-9-]+\.md")` (comment: one file per scorer slug, see
  `bin/factory` score writer) and `DASH_LABEL_MAX = 40` (cap on the label shown in the list).
  Reuse `DASH_LOG_CAP` as the size cap, or add `DASH_SCORE_CAP = DASH_LOG_CAP` with a comment.
- Shared helper `_dash_child(d, sub, name, pattern, what) -> pathlib.Path`: pattern fullmatch, then
  `folder = (d / sub).resolve()`, `p = (folder / name).resolve()`, refuse (400 "invalid <what>
  name") unless `p.parent == folder and p.is_relative_to(jobs_root)`; 404 when not a file.
  `dash_log` is changed to use it (behaviour identical; existing e2e checks prove it). Needs the
  jobs root: pass `jobs` in.
- `_dash_scores(jobs, d) -> list[dict]`: if `scores/` is not a dir → `[]`. For each entry sorted by
  name with `DASH_SCORE.fullmatch` → keep only those `_dash_child` accepts (catch `DashError`; this
  drops outward symlinks so every button works). Label: read at most the first 4 KB (open "rb",
  `read(4096)`, decode with replace) → `_field(text, "LABEL")` → `.strip("`'\" ")` → cut to
  `DASH_LABEL_MAX` → or None. Return `{"name", "scorer": name[:-3], "label"}`.
- `dash_detail` adds `"scores": _dash_scores(jobs, d)`; docstring updated.
- `dash_score(jobs, jid, name) -> str`: `dash_job_dir`, `_dash_child(..., "scores", name,
  DASH_SCORE, "score")`, read the first `cap` bytes; if the file is bigger, prepend
  `[score file is N bytes; showing only the first CAP bytes]\n` (assumption A4).
- Route: `len(parts) == 5 and parts[3] == "scores"` → `dash_score`, text/plain. Update the handler
  docstring route table and the module reading guide / safety notes.

## 2. Page (`dashboard.html`)
Generalise rather than copy:
- `openLogs` → `openItems`: job id → Map(key → entry), key = `"logs/" + name` or `"scores/" + name`.
  Entry stays `{text, error, mode}`.
- `toggleLog(id, name)` → `toggleItem(id, kind, name)`, kind `"logs"` or `"scores"`; URL
  `/api/jobs/<id>/<kind>/<name>` (both parts `encodeURIComponent`). First view after load:
  scores → `"preview"`; logs → `looksLikeMarkdown()` as today.
- `logView(entry)` → `itemView(entry)` (same body; class names may stay `logview`/`views`).
- `renderDetail`: build `scores` like `logs`: per item a row `div.score` with the button
  (`class: "score"`, `aria-expanded`, text `show score <scorer>` / `hide score <scorer>`), a
  `span.label` with `s.label || "—"`, and the open view under it. Empty →
  `el("p", {class: "note"}, "no scores yet")`. Insert `el("h3", {}, "Scores"), ...scores`
  between Rounds and Logs. Use `d.scores || []` so an older server reply does not crash.
- CSS: small rule for `.score .label` (monospace badge). No `text-transform`.
- Update header reading guide (items 6/7), safety paragraph (scores are untrusted too),
  `openItems` comment and docstrings of `renderDetail`, `toggleItem`, `itemView`.

## 3. Tests
`tests/dashboard-render.js`:
- `WITH.scores = [{name:"job-quality.md", scorer:"job-quality", label:"approve"},
  {name:"spec-quality.md", scorer:"spec-quality", label:null}]`; `WITHOUT.scores = []`.
- Fake fetch: `/scores/job-quality.md` → `SCORE_MD` (`LABEL: approve`, a `##` heading, `**bold**`,
  `<script>alert(1)</script>`, `<img src=x onerror=alert(1)>`).
- `snapshot()` adds `scoreButtons`, `scoreLabels`, and whether "no scores yet" is present
  (covered by `text`).
- Scenario after the existing log steps: click `show score job-quality` → redraw → button says
  `hide score job-quality`, fetched URL is `/api/jobs/001-with/scores/job-quality.md`, Preview
  pressed, an `H5`/`H4` + `STRONG` present, `<script>` only as text, `onAttrs` empty → click Raw →
  redraw → pre equals `SCORE_MD` → click the button again → closed. Existing log assertions must
  keep passing (check `clickFetched` stays a per-step list).

`tests/e2e.py`:
- `test_dashboard_render`: assert the above (AC1, AC2, AC5 UI) with `ok   …` lines; update docstring.
- `test_dashboard` (job 1 already has `scores/job-quality.md` etc. from `fake-harness.py`,
  `LABEL: approve`): before starting the server, in job 1's `scores/` add
  - `big.md` of `DASH_LOG_CAP + 100` bytes starting with `LABEL: approve`;
  - symlink `outside.md` → a file in `proj/` (outside `factory/jobs`);
  - symlink `leak.md` → `../job.json`;
  - `Bad_Name.md` (pattern mismatch).
  Symlink creation may fail on Windows → catch `OSError`, print `skip` for the symlink part only.
  Checks: detail `scores` lists `job-quality.md` with label `approve`, `big.md`, and NOT
  `outside.md`, `leak.md`, `Bad_Name.md`; fetch `job-quality.md` → 200 text/plain starting with
  `LABEL:`; `big.md` → body starts with the cut note and is ≤ cap + note; bad-request table gets
  `scores/..%2Fjob.json`, `scores/..%5Cjob.json`, `scores/%2Fetc%2Fpasswd`, `scores/Bad_Name.md`,
  `scores/outside.md`, `scores/leak.md` → 400, `scores/nope.md` → 404. A job without `scores/`
  (job 2 or 3, or one whose `scores/` is removed in a copy) → `"scores": []`.
  Keep the "3 jobs" count: add no job folder. Update the docstring.

## Risks
- Breaking the log path while generalising: covered by the unchanged log assertions.
- Symlink tests on Windows: guarded skip, Linux CI runs them.
- Untrusted label/markdown → XSS: text-only rendering, existing CSP, tested fixtures.
