# Plan: fix Rounds/Logs rendering and metadata line in the dashboard (issue #20)

## Files
| File | Change |
|---|---|
| `plugins/software-factory/dashboard/dashboard.html` | fix `renderDetail`; wrap meta text parts in `<span>`; comments |
| `tests/dashboard-render.js` (new) | Node script: fake DOM, load page script, render two fixtures, print JSON result |
| `tests/e2e.py` | new `test_dashboard_render()`; called from `test()`; module docstring updated |

Nothing in `dashboard.py`, the orchestrator, or protected paths changes.

## 1. `dashboard.html`
- In `renderDetail`, pass `...rounds` and `...logs` to `replaceChildren`. Add a comment: why
  (`replaceChildren` stringifies arrays, unlike `el()` which flattens them).
- Metadata line in `renderDetail`: wrap `d.state`, `"round " + d.round` and the spec text each in
  `el("span", {}, ...)`. Comment: adjacent text in a flex row is one item, so the gap does not
  apply; a span per part makes the gap work.
- In `card()`: wrap `"round " + job.round` in a span the same way (consistency; prevents the same
  bug if text is ever added after it).
- Update the `renderDetail` docstring if needed. Keep the "no innerHTML" rule (e2e checks it).

## 2. `tests/dashboard-render.js` (Node, no packages)
Run as `node tests/dashboard-render.js <path-to-dashboard.html>`.
- Read the HTML, extract the single `<script>…</script>` body.
- Fake DOM (small classes): `FakeNode`, `FakeText extends FakeNode`, `FakeElement extends FakeNode`
  with `tagName`, `attributes`, `children`, `setAttribute`, `addEventListener`, `appendChild`,
  `replaceChildren(...args)` (non-nodes become text via `String(arg)`, like a browser),
  `textContent` getter/setter, `hidden`, `className`, and `toString()` returning
  `[object HTML<Tag>Element]` (mimics the browser so the old bug is reproduced).
  `document.createElement/createTextNode/getElementById/addEventListener`. Pre-create the ids the
  page uses: `board`, `status`, `detail`, `detail-body`, `close`.
- Globals in a `vm` context: `document`, `Node = FakeNode`, `fetch` (records URLs, returns a
  resolved fake response with `ok: true`, `json()`/`text()`), `setInterval` (no-op), `console`.
- Run the script in the context (top-level `refresh()` runs against the fake fetch; harmless).
- Fixture A (with): one round `{round:1, gate:"PASS", reviews:{code:"PASS"}, build:"Built it."}`,
  logs `["builder-round1.log"]`, history one entry, `has_spec: true`, `pr` http URL.
- Fixture B (without): `rounds: []`, `logs: []`, `round: 0`, `has_spec: false`, `pr: null`.
- For each: call `renderDetail(fixture)`, collect panel `textContent`, the meta line's child
  tags/texts, the log buttons' texts. For A, fire the first log button's click listener and record
  the fetched URLs.
- Print one JSON object to stdout; exit 0. Any exception: print to stderr, exit 1.

## 3. `tests/e2e.py`
- New `test_dashboard_render()` with a docstring. If `shutil.which("node")` is None: print
  `skip dashboard render check: node not found` and return.
- Run the JS helper with `run(...)`, parse the JSON, and assert the acceptance criteria
  (`sys.exit("FAIL: ...")` on failure, `print("ok   ...")` per check, matching existing style).
- Call it from `test()` right after `test_dashboard(proj)` (it needs no project; placing it there
  keeps the dashboard checks together). Mention it in the module docstring.

## Risks
- The fake DOM may drift from real browser behaviour. Kept minimal and documented; the real-browser
  behaviour that matters (`replaceChildren` stringifies non-nodes) is mirrored on purpose.
- When `node` is missing the render test skips; the gate container has Node, so CI still runs it.
