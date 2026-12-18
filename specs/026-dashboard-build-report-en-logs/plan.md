# Plan: markdown build report and closable logs (issue #26)

Files touched:
- `plugins/software-factory/dashboard/dashboard.html` (renderer, Rounds, Logs, CSS, comments)
- `tests/dashboard-render.js` (fixtures, fake fetch per log, snapshot data, clicks)
- `tests/e2e.py` (`test_dashboard_render` assertions; `test_dashboard` external-resource check)
- `README.md` line ~70: one sentence ("build summary rendered as markdown; logs raw or as a
  markdown preview"). Nothing else.

No server change: the CSP already allows inline script/style only, and an `<a target=_blank>` needs
nothing extra.

## 1. Renderer (`dashboard.html`, new section between `el()` helpers and `renderBoard`)
`renderMarkdown(text) -> Array<Node>`: returns block elements; callers pass the array into `el()`
(which flattens). Two layers, both linear scans, no backtracking-prone regexes on whole text:

- **Blocks** — `mdBlocks(text)`: split on `\n` (strip `\r`). Walk lines with an index:
  - line matching ``/^\s*```/`` → collect lines until the next fence line (or end) →
    `el("pre", {}, el("code", {}, lines.join("\n")))` — content is TEXT, never parsed inline.
  - `/^(#{1,6})\s+(.*)$/` → `el("h" + min(3 + level, 6), {}, mdInline(rest))` (assumption A1);
    strip trailing `#`s.
  - `/^\s*[-*+]\s+(.*)$/` → gather consecutive such lines → `ul` of `li`s.
  - `/^\s*\d+[.)]\s+(.*)$/` → gather consecutive such lines → `ol` of `li`s. (Optionally keep the
    first number via `start` attribute — digits only, so safe.)
  - blank line → ends the current paragraph.
  - otherwise → gather lines until blank / another block start → `el("p", {}, mdInline(joined))`.
- **Inline** — `mdInline(s) -> Array<string|Node>`: scan left to right with an index. At each
  position try, in this order:
  1. `` ` `` → find the next `` ` ``; if found → `el("code", {}, inner)` (inner is literal text).
  2. `[` → match `/^\[([^\]]*)\]\(([^)\s]*)\)/` at this position; if url passes
     `/^https?:\/\//i` → `el("a", {href: url, target: "_blank", rel: "noopener noreferrer"},
     mdInline(label))`; else emit the whole match as plain text and continue after it.
  3. `**` / `__` → find the closing same marker; if found → `el("strong", {}, mdInline(inner))`.
  4. `*` / `_` → find the closing same char (non-empty, not followed by a space at open) →
     `el("em", {}, mdInline(inner))`. For `_`, only when not inside a word (so `snake_case_name`
     stays text).
  5. else append the char to a text buffer.
  Unmatched markers are plain text. Recursion depth is bounded by the nesting in one line.
- Safety (comment it): every string goes through `el()` → text node. The only input-derived
  attribute is a link `href` that passed the http(s) check, set with `setAttribute` (cannot break
  out of the attribute). `start` on `ol` is digits only. No `innerHTML`, no `insertAdjacentHTML`,
  no `DOMParser`.
- Reuse: let `prLink()` and the renderer share one `isHttpUrl(s)` helper.

## 2. Rounds
In `renderDetail`, replace `el("pre", {}, r.build)` with
`el("div", {class: "md"}, renderMarkdown(r.build))`.

CSS: `.md` block with modest margins; `.md h4,.md h5,.md h6` sizes; `.md code` monospace with a
light background; `.md pre` reuses the existing `pre` style. Must not use `text-transform`.

## 3. Logs: state, toggle, Preview/Raw
`openLogs`: jobId → Map(logName → entry), where entry is a plain object
`{text: string|null, error: string|null, mode: "raw"|"preview"}` (no DOM node kept any more; the
panel is rebuilt from the entry on every redraw, so a refresh keeps state without node moving).

- `renderDetail`: for each log name, `entry = shown.get(name)`.
  Button text = `entry ? "hide log " + name : "show log " + name`; `onclick: () => toggleLog(d.id, name)`;
  `aria-expanded` = `"true"`/`"false"`. When entry exists, append `logView(d.id, name, entry)`.
- `logView(...)`: `div.logview` with a `div.views` holding two buttons `Preview` / `Raw`
  (`aria-pressed`), then the body:
  - text still null → `el("pre", {}, entry.error || "loading…")`
  - mode raw → `el("pre", {}, entry.text)`
  - mode preview → `el("div", {class: "md"}, renderMarkdown(entry.text))`
  Clicking a view button sets `entry.mode` and calls `loadDetail()` (or re-renders) — the choice
  lives in the entry, so it survives the poll.
- `toggleLog(id, name)` (replaces `showLog`): if open → `shown.delete(name)`, redraw. Else create
  entry `{text: null, error: null, mode: "raw"}`, store it, redraw, fetch; on success set
  `entry.text` and `entry.mode = looksLikeMarkdown(text) ? "preview" : "raw"` then redraw; on error
  set `entry.error`. Write only into the captured `entry` object: if the user closed (or closed and
  re-opened) the log meanwhile, the stale fetch changes an entry that is no longer in the map and
  the redraw ignores it. Redraw via `loadDetail()` like today (keeps "user clicked another card"
  guard).
- `looksLikeMarkdown(text)`: look at the first 200 lines only (logs can be large); true when any
  line matches a heading `/^#{1,6}\s+\S/` or a fence ``/^\s*```/``, or when at least 2 lines are list
  items AND the text has `**` or a `` `code` `` span. Plain log lines → false. Document the magic
  number 200 and that a wrong guess is harmless.

Performance note: a very large log in Preview renders many nodes; acceptable for the opt-in view
(Raw remains a single text node). Mention it in a comment.

## 4. Tests
`tests/dashboard-render.js`:
- Fake fetch returns a log body per log name: `builder-round1.log` → `LOG_TEXT` (plain);
  `report.md.log` (new) → `MD_LOG` (markdown + `<script>` + `<img onerror>` + good/bad links).
- `WITH.rounds[0].build` becomes a markdown report: heading, `##` heading, bold, numbered and bullet
  list, code span, fenced block containing `<script>alert(1)</script>`, a raw
  `<img src=x onerror=alert(1)>`, `[ok](https://example.invalid/ok)`, `[bad](javascript:alert(1))`,
  `[bad2](data:text/html,x)`. Keep "Built it." in it so the old assertion still holds.
- `snapshot()` adds: `tags` (all tag names in the panel), `anchors` ([{href, rel, target, text}]),
  `onAttrs` (attribute names starting with `on` — must be empty), `roundText` (text of the first
  `.round` `.md`), `views` (per open log: pressed button label), `mdCount`.
- Scenario: render → click log 1 (plain) → redraw → expect `hide log`, Raw, pre == LOG_TEXT →
  click log 2 (markdown) → expect Preview → click its `Raw` → redraw → Raw kept, pre == MD_LOG →
  click `Preview` → redraw → preview kept → click log 1 button again → redraw → `show log` again,
  log 1 text gone. Emit each snapshot in the JSON.
- The fake DOM may need nothing new (only `createElement`, `createTextNode`, `setAttribute`,
  `addEventListener`, `appendChild`, `replaceChildren`, `textContent`). If the page needs more,
  add the smallest fake with a comment.

`tests/e2e.py`:
- `test_dashboard_render`: keep existing checks (update the `logButtons` after-click expectation to
  `hide log …`), add checks for AC1–AC6, each with an `ok   …` line; update its docstring and the
  module docstring line about the render check.
- `test_dashboard`: add `"<script src"` and `"<link"` not in the served page (AC7), next to the
  existing `.innerHTML` check.

## Risks
- XSS through a renderer mistake (main risk): mitigated by "text nodes only", a single http(s)
  check for `href`, AC2/AC3 tests, and the CSP as second line.
- Heuristic misclassification: harmless, user can switch.
- Fake-DOM drift: the test only proves behaviour against the fake; keep the page to the DOM API
  subset the fake implements.
