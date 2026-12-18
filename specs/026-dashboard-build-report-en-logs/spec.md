# Spec: dashboard shows build report and logs as markdown; logs can be closed again (issue #26)

## What and why
The dashboard's side panel (`plugins/software-factory/dashboard/dashboard.html`) shows the build
report under **Rounds** as plain text in a `<pre>`. The report is markdown, so the user sees raw
`# Build report`, `**…**`, `1.` / `-` list markers and backticks. That reads badly.

Under **Logs**, the `show log …` button opens a log, but there is no way to close it again.

The text in both places comes from issues and AI agents, so it is **untrusted**. The page's rule
"shown as text, never as HTML" (no `innerHTML`, everything through `el()` and text nodes) must stay.
The dashboard has no npm packages and no CDN, and that must stay too.

## Functional requirements
- **FR1 Markdown renderer.** A small renderer inside `dashboard.html` turns markdown text into DOM
  nodes, built only with `el()` / text nodes. Supported subset:
  - ATX headings `#` … `######` (a `#` followed by a space);
  - paragraphs (consecutive non-blank lines; a blank line ends them);
  - bullet lists (`-`, `*`, `+`) and numbered lists (`1.` or `1)`);
  - fenced code blocks (```` ``` ```` … ```` ``` ````; an unclosed fence runs to the end of the text);
  - inline: `code spans`, `**bold**` / `__bold__`, `*italic*` / `_italic_`, `[text](url)` links.
  Anything else is shown as plain text. Unknown or broken syntax never throws; it falls back to text.
- **FR2 Safe HTML.** Raw HTML in the input (`<script>`, `<img onerror=…>`, `<a href=…>`, …) is shown
  as literal characters. The renderer never creates an element whose tag or attributes come from
  the input, except the `href` of a link that passed FR3.
- **FR3 Safe links.** `[text](url)` becomes an `<a>` only when `url` starts with `http://` or
  `https://` (case-insensitive). It gets `target="_blank"` and `rel="noopener noreferrer"`.
  Any other target (`javascript:`, `data:`, `vbscript:`, relative, empty) leaves the whole
  `[text](url)` as plain text.
- **FR4 Build report.** Under Rounds, the build report is rendered with FR1 instead of a `<pre>`.
  "no build report" stays as is.
- **FR5 Log toggle.** The log button reads `show log <name>` when the log is closed and
  `hide log <name>` when it is open. Clicking toggles. Closing removes the log from the panel.
- **FR6 Preview / Raw.** An open log shows two small buttons, **Preview** and **Raw**. Raw shows the
  exact original text in a `<pre>` (via text, as today). Preview shows it rendered with FR1.
  The active choice is marked (`aria-pressed="true"`).
- **FR7 Default view.** When a log is opened, it starts in Preview if the text "looks like markdown"
  (see plan §3), otherwise in Raw.
- **FR8 Survives refresh.** The open/closed state and the Preview/Raw choice of each log are kept in
  the existing `openLogs` map and survive the 10-second redraw of the panel.
- **FR9 Comments.** New code follows CLAUDE.md (English, "Jip and Janneke" comments, docstrings).
  Stale comments are updated: the file header (reading guide, safety note), the `openLogs` note,
  the `loadDetail()` and `showLog()` docstrings.

## Acceptance criteria
- AC1 A build report with a heading, bold, a list and a code span renders as `h*`, `strong`, `ul`/`ol`
  + `li` and `code` elements; its visible text contains no `#`, `**` or backtick.
- AC2 `<script>` and `<img src=x onerror=…>` in a build report and in a log (Preview and Raw) appear
  as literal text. No `SCRIPT` or `IMG` element and no attribute whose name starts with `on`
  exists anywhere in the panel.
- AC3 `[x](javascript:…)` and `[x](data:…)` produce no `<a>`; `[x](https://…)` produces exactly one
  `<a>` with that `href` and `rel="noopener noreferrer"`.
- AC4 The log button shows `show log …`, then `hide log …` after a click, and `show log …` after a
  second click (log gone). Open/closed is the same after a redraw.
- AC5 Preview/Raw switches the view; Raw's `<pre>` text equals the original log text exactly; the
  choice is the same after a redraw.
- AC6 A plain-text log (e.g. `LOG LINE one\nLOG LINE two`) opens as Raw; a markdown log opens as Preview.
- AC7 The page still contains no `.innerHTML`, no `<script src` and no `<link` (no external script or
  stylesheet).
- AC8 `tests/dashboard-render.js` and `tests/e2e.py` cover AC1–AC7; `python3 tests/e2e.py` and
  `python factory/checks.py` pass.

## Assumptions (nobody was available to answer; decided from the issue, intake and code)
- A1 Markdown headings map to `h4`–`h6` (`#`→h4, `##`→h5, `###`+→h6), so they sit below the panel's
  own `h2`/`h3` and are not caught by the `#detail h3` uppercase style.
- A2 Lists are flat. Indented (nested) items are shown as items of the same list. No tables,
  blockquotes, images, HTML, bare-URL autolinks or reference-style links (shown as text).
- A3 Paragraph lines are joined with a space, as in standard markdown.
- A4 The build report gets no Raw toggle; the issue asks for one only for logs (the raw build report
  is also in the builder log).
- A5 Closing and re-opening a log fetches it again and starts in the default view (FR7) again.
  An open log is not re-fetched on refresh (today's behaviour).
- A6 "Looks like markdown" is a cheap heuristic, not a parser; a wrong guess is harmless because the
  user can switch.

## Out of scope
Server changes (`dashboard.py`, CSP), the board/cards, a Raw toggle for the build report, live
re-fetching of open logs, full CommonMark, syntax highlighting, protected paths (`factory/**`,
`.github/workflows/*`, `Dockerfile`, `requirements*.txt`).
