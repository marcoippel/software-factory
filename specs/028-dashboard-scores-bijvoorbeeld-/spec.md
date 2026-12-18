# Spec: show the scorers' explanations in the dashboard detail panel (issue #28)

## What and why
The factory writes one explanation file per scorer (judge): `factory/jobs/<id>/scores/<slug>.md`.
Its first line is `LABEL: <value>`, the rest says why. The dashboard side panel shows the timeline,
rounds and logs, but not these files. So today you cannot see *why* a job got `score=1.00` without
opening the folder on disk. This change adds a read-only **Scores** section to the panel.

## Acceptance criteria
1. `GET /api/jobs/<id>` returns a `scores` list. One item per file directly in `scores/` whose name
   matches `DASH_SCORE` (`[a-z0-9-]+\.md`) and that resolves to a regular file directly inside that
   `scores/` folder (and inside `factory/jobs`). Item: `{"name": "job-quality.md", "slug":
   "job-quality", "label": "good" | null}`. Sorted by name. No `scores/` folder → `[]`, no error.
2. `label` is read with the same `_field(text, "LABEL")` the orchestrator uses, from at most the
   first 4 KB of the file, and cut to 40 characters. Missing → `null`.
3. `GET /api/jobs/<id>/scores/<name>` returns the text as `text/plain`. Same checks as the log
   endpoint: bad name (pattern, `..`, `/`, `\`, `%2F`) → 400; a symlink that resolves outside
   `scores/` or outside `factory/jobs` → 400; valid name but no file → 404.
4. A score file larger than 2 MB (`DASH_LOG_CAP`) is cut: the reply holds the **first** 2 MB plus a
   one-line note that it was cut.
5. The panel shows a **Scores** heading below Rounds and above Logs. Per item: one button
   `show score <slug>` / `hide score <slug>` (with `aria-expanded`), and the label value next to it,
   visible without opening. A job with no scores shows `no scores yet`.
6. Opening a score fetches it and shows it rendered as markdown (the #26 renderer) with a
   Preview/Raw switch; Preview is the first view. Open/closed state and the chosen view survive
   the 10-second refresh, like logs. HTML in a score file stays text; only http(s) links are links.
7. All scorers on disk are shown (also `spec-quality` and project scorers from
   `factory/scorers/<slug>/`), because the list comes from the folder, not from a fixed list.
8. The dashboard stays read-only (GET only). No change to `bin/factory` or the file format.
9. Tests: `tests/dashboard-render.js` and `tests/e2e.py` cover AC1–AC7, including the API and the
   refusals (`..`, path, bad pattern, symlink outside `factory/jobs`). `python3 tests/e2e.py` and
   `python factory/checks.py` pass. New code has English "Jip and Janneke" comments (CLAUDE.md).

## Assumptions (no one could be asked)
- A1. Name pattern `[a-z0-9-]+\.md`, as in the intake. A project scorer whose folder name has other
  characters (e.g. `_` or capitals) is not listed. Safe default; the orchestrator's own `slug()`
  only makes `[a-z0-9-]`.
- A2. The label shown is the raw `LABEL:` text from the file (as the issue asks), not the number
  from `job.json`. It is untrusted, so it is shown as text only and cut to 40 characters.
- A3. A big score file is cut at the **start** (keep the head), unlike logs (keep the tail),
  because the label and the explanation start at the top.
- A4. Reading the label for the list only reads 4 KB per file, after the same resolve checks as the
  file endpoint, so listing never reads a file outside `scores/`.
- A5. Preview is the first view for a score (it is always markdown), so no guess is needed.
- A6. Placement: Scores directly above Logs (the issue allows "above or next to").

## Out of scope
- Showing scores on the board cards, sorting/filtering by score, or the numbers from `job.json`.
- Any change to how scorers run or write their files; any write action in the dashboard.
