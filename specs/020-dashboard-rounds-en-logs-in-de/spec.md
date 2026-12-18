# Spec: dashboard detail panel shows `[object HTMLElement]` for Rounds and Logs (issue #20)

## What and why
In the dashboard's side panel (`plugins/software-factory/dashboard/dashboard.html`, `renderDetail`),
the **Rounds** and **Logs** sections show the literal text `[object HTMLParagraphElement]` /
`[object HTMLDivElement]` instead of their content. Logs cannot be opened from the dashboard.

Cause: `rounds` and `logs` are *arrays* of DOM nodes. They are passed as single arguments to
`replaceChildren(...)`. `replaceChildren` only takes nodes and strings, so it turns each array into
a string. The `el()` helper does flatten arrays, but it is not used for these two sections.

A small extra bug: the metadata line under the title runs text together (`round 0no spec yet`).
`.meta` is a flex row with a gap, but adjacent *text* children form one anonymous flex item, so the
gap never appears between them.

## Functional requirements
- FR1 Rounds: for each round, show "Round N", the gate verdict, the reviews and the build report
  (or "no build report"). With no rounds, show "no rounds yet".
- FR2 Logs: for each log, show a button "show log <name>". Clicking it fetches the log and shows it
  under the button (existing `showLog` behaviour). With no logs, show "no logs yet".
- FR3 Neither section ever shows text starting with `[object `.
- FR4 The detail panel's metadata line is readable: every part (state, risk, "round N", PR,
  "spec written"/"no spec yet") is a separate item, so the existing flex gap separates them.
  The card's meta line gets the same treatment where it has text parts.
- FR5 A test renders the detail panel for a job **with** rounds and logs and a job **without**
  any, and checks FR1–FR4.

## Acceptance criteria
- With rounds: panel text contains "Round 1", "Gate: PASS", the reviewer verdict, and the build text.
- Without rounds: panel shows "no rounds yet".
- With logs: one `button.log` per log with text "show log <name>"; clicking it requests
  `/api/jobs/<id>/logs/<name>`. Without logs: "no logs yet".
- No `[object ` anywhere in the rendered panel text.
- Metadata: "round 0" and "no spec yet" are separate child elements of the meta line (no text run
  `round 0no spec yet`).
- `python3 tests/e2e.py` and `python factory/checks.py` pass.
- New/changed code has Jip-and-Janneke English comments; existing comments stay true.

## Assumptions (no one to ask; answered from issue, intake and code)
- A1 Fix by spreading the arrays into `replaceChildren` (`...rounds`, `...logs`). It is the smallest
  change and keeps the current DOM shape (sections stay direct children of `#detail-body`).
- A2 "Readable metadata" = each text part wrapped in its own `<span>`; the existing `gap: 6px` of
  `.meta` gives the space. No new separator character is needed. (Either a span or a visible "·"
  satisfies the intake; spans keep the look consistent with the cards.)
- A3 Test runner: Node.js is the only cheap way to run the page's script. It is in the runner image
  (Dockerfile installs Node for `claude`) and available here. No npm packages: a tiny hand-written
  fake DOM. When `node` is not on PATH (e.g. a Windows dev box), the test prints `skip ...` and the
  rest of the e2e still runs — same pattern as the existing Windows "skip clean-stop" check.
- A4 The test reads `dashboard.html` from disk (no server needed) and calls `renderDetail` directly.
- A5 The fake DOM's `replaceChildren` mimics the browser: non-node arguments become `String(arg)`,
  and fake elements stringify as `[object HTML…Element]`. So the test fails on the old code (proves
  the regression is caught).

## Out of scope
- Any wider dashboard redesign, styling changes, new features, changes to `dashboard.py` or its API.
- Adding npm/jsdom or any dependency; touching protected paths (`factory/**`, `requirements*.txt`,
  `Dockerfile`, `.github/workflows/*`).
