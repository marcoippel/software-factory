# Design and open items

## Principles

1. **Hard rules in a script, judgement in agents.** The state machine in `bin/factory` only knows legal transitions. Agents write a result file; the script decides what happens next.
2. **Everything that differs per customer sits behind an adapter or in config.** AI tool, platform and technology can be swapped independently.
3. **Fail closed.** An unreadable intake outcome counts as high risk, an unreadable review verdict as "changes needed", a crash parks the job as `failed`.
4. **Human at the important points.** Spec approval up front (always by default), review and merge afterwards. There is no auto-merge.

## States

```
new → intake → spec → spec_review → build → gate → review → ready
        │ ↘ needs_info (waiting for author)  ↑      │       │
        └→ rejected                          └──────┴───────┘  (back to build at most `rounds` times)
                                 after the last round → needs_human
```

`failed` is reachable from every live state. `ready`, `needs_human`, `rejected` and `failed` are final states.

## What has been tested

- `tests/e2e.py`: full flow with fake adapters. Three scenarios pass: happy path to draft PR, failing checks, change to a protected path. It also verifies that only `factory/*` branches are pushed and that PRs are drafts.
- **Real-world run on the VisKalender project** (with an MCP server implemented there):
  - **The GitHub adapter** worked against a real repo.
  - **Installation** via `/plugin marketplace add` and `${CLAUDE_PLUGIN_ROOT}` in skills worked in a real Claude Code session.
  - **`factory init`** ran end to end against a real platform.
  - **Spec Kit headless:** it did not work non-interactively, so the spec-writer used the fallback of writing spec/plan/tasks directly.

## What has not been verified yet

- **The Claude Code adapter** (`adapters/harness/claude-code.py`): the options used (`-p`, `--permission-mode acceptEdits`, `--allowedTools`, prompt via stdin) have not been explicitly verified against the installed version.
- **Spec Kit headless:** the spec-writer prompt still describes the Spec Kit steps, which did not work in a non-interactive session. The prompt should make the direct-writing fallback the default.

## Deliberately not built yet

- Multiple jobs at the same time (currently sequential, `concurrency: 1`).
- Dashboard, scorers and benchmarks.
- Adapters for Codex and Azure DevOps (stubs with the interface).
- Re-editing a spec based on comments (now: remove the label and start again).
- A second profile besides `dotnet`.

## Relation to other factories

- **ZazenCodes v2** (GPLv3): inspiration for the issue-driven loop, intake, the gate as a script, and escalation. **No code was copied.**
- **Open Factory Spec** (MIT): inspiration for `factory.yaml`, stages with gates, separation of flow and runtime, and the idea of scorers and benchmarks. `factory.yaml` here is **inspired by** that spec but not validated against it; a mapping or export to the official format is a follow-up step.
- **Spec Kit** is used in the spec step.

## License

To be chosen. A LICENSE file has deliberately not been added.
