# Design and open items

## Principles

1. **Hard rules in a script, judgement in agents.** The state machine in `bin/factory` only knows legal transitions. Agents write a result file; the script decides what happens next.
2. **Everything that differs per customer sits behind an adapter or in config.** AI tool, platform and technology can be swapped independently.
3. **Fail closed.** An unreadable intake outcome counts as high risk, an unreadable review verdict as "changes needed", a crash parks the job as `failed`.
4. **Human at the important points.** Spec approval up front (always by default), review and merge afterwards. There is no auto-merge, unless a project opts in with `auto_merge: low`: then GitHub auto-merges the PR of a low-risk job once the required checks pass.

## States

```
new → intake → spec → spec_review → build → gate → review → ready
        │ ↘ needs_info (waiting for author)  ↑      │       │
        └→ rejected                          └──────┴───────┘  (back to build at most `rounds` times)
                                 after the last round → needs_human
```

`spec_review → spec` is the spec revision loop: a human comments on the issue and adds `factory:revise`, and the spec-writer rewrites the spec from the previous version and those comments. There is no limit on the number of revisions (`spec_round` counts them); a human starts each one. When `revise` and `approved` are both set, `revise` wins and the approval is removed (fail closed).

`failed` is reachable from every live state. `ready`, `needs_human`, `rejected` and `failed` are final states.

## What has been tested

- `tests/e2e.py`: full flow with fake adapters. Three scenarios pass: happy path to draft PR, failing checks, change to a protected path. It also verifies that only `factory/*` branches are pushed and that PRs are drafts.
- **Real-world run on a separate project** (one that implements an MCP server):
  - **The GitHub adapter** worked against a real repo.
  - **Installation** via `/plugin marketplace add` and `${CLAUDE_PLUGIN_ROOT}` in skills worked in a real Claude Code session.
  - **`factory init`** ran end to end against a real platform.
  - **Spec Kit headless:** it did not work non-interactively, so the spec-writer used the fallback of writing spec/plan/tasks directly.

## Scorers

A judge agent grades a finished job (`ready` or `needs_human`) against rubrics in `scorers/<slug>/scorer.md`. Decisions:

- **Outside the state machine.** A grade never changes a job's state, so a wrong judge can never block or release work. The human gates stay the only gates.
- **Fail closed on the grade.** A missing or unknown label scores 0. A broken or crashing scorer leaves an error entry; it never stops the job or the other scorers.
- **Whole-job scope only.** The Open Factory Spec can also aim a scorer at one worker or stage. We refuse `workers`/`stages` in the file instead of ignoring them.
- **Graded once, when the job finishes.** Jobs that were already finished are not graded again on every run (that would cost tokens each time). `factory score <issue> --run` does it on request.
- **Cost knobs:** `scoring.enabled`, the per-scorer `samplingRate`, and the model per scorer.
- Not verified yet: the judge prompt (`agents/scorer.md`) and the default rubrics against real agents. The e2e test uses a fake judge, so it proves the wiring, not the quality of the grades.

## What has not been verified yet

- **The Claude Code adapter** (`adapters/harness/claude-code.py`): the options used (`-p`, `--permission-mode acceptEdits`, `--allowedTools`, prompt via stdin) have not been explicitly verified against the installed version.
- **Spec Kit headless:** the spec-writer prompt still describes the Spec Kit steps, which did not work in a non-interactive session. The prompt should make the direct-writing fallback the default.

## Deliberately not built yet

- Multiple jobs at the same time (currently sequential, `concurrency: 1`).
- Dashboard and benchmarks. (Scorers exist now; benchmarks would replay fixed tasks and use the scorers as the measuring stick.)
- Adapters for Codex and Azure DevOps (stubs with the interface).
- Re-editing a spec based on comments (now: remove the label and start again).
- A second profile besides `dotnet`.

## Relation to other factories

- **ZazenCodes v2** (GPLv3): inspiration for the issue-driven loop, intake, the gate as a script, and escalation. **No code was copied.**
- **Open Factory Spec** (MIT): inspiration for `factory.yaml`, stages with gates, separation of flow and runtime, and the idea of scorers and benchmarks. `factory.yaml` here is **inspired by** that spec but not validated against it; a mapping or export to the official format is a follow-up step.
- **Spec Kit** is used in the spec step.

## License

To be chosen. A LICENSE file has deliberately not been added.
