# Spec: show the scorers' explanations in the dashboard detail panel (issue #28)

## What and why
The factory writes one file per scorer (judge) in `factory/jobs/<id>/scores/<slug>.md`. Line 1 is
`LABEL: <value>`; the rest explains why the judge chose that label. The dashboard shows rounds and
logs, but not these files. To learn *why* a job got e.g. `score=1.00` you must open the folder by
hand. This change adds a read-only **Scores** section to the side panel, built the same way as the
Logs section (#20, #26).

## User-visible behaviour
- The side panel gets a section **Scores**, after Rounds and before Logs.
- One row per score file on disk (`job-quality`, `spec-quality`, and any custom scorer from
  `factory/scorers/<slug>/`), sorted by name.
- Each row has a toggle button `show score <slug>` / `hide score <slug>` (`aria-expanded`), and the
  label value from the `LABEL:` line next to it, visible without opening (e.g. `approve`).
  No LABEL line → `—`.
- An open score shows a Preview/Raw switch (same as logs). It opens in **Preview** (rendered with
  the #26 markdown renderer). Open/closed state and the chosen view survive the 10 s refresh.
- A job without `scores/` or with no valid score files shows `no scores yet`, without error.

## API
- `GET /api/jobs/<id>` adds `scores`: a list of `{"name": "<slug>.md", "scorer": "<slug>",
  "label": "<value>" | null}`. Only names that the score endpoint would accept are listed.
- `GET /api/jobs/<id>/scores/<name>` returns the file as `text/plain; charset=utf-8`.
  Errors: bad name, traversal, or a symlink that leaves `scores/` or `factory/jobs` → 400 JSON;
  valid name but no such file → 404 JSON.
- Size cap 2 MB per file (same constant as logs). Larger files are cut and a one-line note says so.

## Safety requirements
- Names come from disk and from the URL: strict pattern `DASH_SCORE = [a-z0-9-]+\.md` (fullmatch).
- The resolved file must sit directly in the job's resolved `scores/` folder and inside the
  resolved `factory/jobs` folder (same two checks as `dash_log`). Symlinks that point outside are
  refused, and are not listed.
- The content is never executed as HTML: text nodes only via `el()`/`renderMarkdown()`; the CSP
  stays unchanged. The label value is shown as text and is length-capped.
- The dashboard stays read-only (GET only, no writes).

## Acceptance criteria
1. A job with scores shows a Scores section with one item per scorer and its label value.
2. A score opens and closes with its button and is rendered as markdown; Preview/Raw works and
   survives a redraw. HTML in a score (`<script>`, `<img onerror>`) stays text.
3. The API refuses `..`, encoded `/` or `\`, names not matching the pattern, and a symlink pointing
   outside `scores/` / `factory/jobs` (400), and an unknown valid name (404). Tested.
4. A file over 2 MB is cut with a note. Tested.
5. A job without `scores/` gives `"scores": []` from the API and `no scores yet` in the UI.
6. Tests added to `tests/dashboard-render.js` and `tests/e2e.py` (UI and API). `python3 tests/e2e.py`
   and `python factory/checks.py` pass.
7. New and changed code has English "Jip and Janneke" comments; no stale comments (CLAUDE.md).

## Assumptions (no one to ask; answered from issue, intake and code)
- A1. Scorer slugs are lowercase kebab-case (`[a-z0-9-]+`), like the plugin's scorers and the
  orchestrator's `slug()`. A file with another name is simply not listed (fail closed).
- A2. The label is read from the file (as the issue asks), not from `job.json`. Reading uses the
  dashboard's existing `_field()` on the first lines only; surrounding backticks/quotes are
  stripped like the orchestrator does. Shown as text, cut to 40 characters.
- A3. Scores open in Preview by default (they are markdown by design); the user can switch to Raw.
- A4. For a too-large score file we keep the **start** of the file (the LABEL line and the
  explanation start there), unlike logs which keep the end. The note says which part is shown.
- A5. "Under Rounds and above or next to Logs" → placed between Rounds and Logs.
- A6. The numeric score from `job.json` is not shown; the issue asks for the label value only.

## Out of scope
- Changing how the orchestrator writes scores, the `job.json` schema, or the scorers themselves.
- Showing scores on the board cards. Any write action. Protected paths (`factory/**`, workflows,
  `Dockerfile`, `requirements*.txt`).
