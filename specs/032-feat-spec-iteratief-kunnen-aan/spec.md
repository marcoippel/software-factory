# Spec: revise a spec through issue comments and the label `factory:revise` (issue #32)

## What and why

When the factory has written a spec, the job waits in `spec_review`. Today a human can only
approve (`factory:approved` → `build`) or stop (close the issue / remove `factory` → `rejected`).
There is no way to say "almost right, change this". The text under the posted spec even promises
"comment what you want and ask the factory to rework it", but no code does that, and
`TRANSITIONS` does not allow `spec_review -> spec`.

This change adds a human-driven revision loop:

1. The factory posts the spec on the issue; the job is in `spec_review`.
2. A human writes one or more comments on the issue with what must change.
3. The human adds the label `factory:revise`.
4. The next `factory run` sees the label, collects the issue comments posted after the last spec
   was posted, and sends the job back to `spec`. The spec-writer gets the previous spec and those
   comments (as untrusted data), writes a new spec, and the factory posts it as a new comment.
   `factory:revise` is gone; `factory:spec-review` stays; the job is in `spec_review` again.
5. Repeat until the human adds `factory:approved`.

## Acceptance criteria

1. With `factory:revise` on an open, triggered issue whose job is in `spec_review`, the factory
   rewrites the spec and posts it as a new issue comment.
2. The rewrite receives the previous `spec.md` (result file) and only the issue comments made
   after the previous spec post. Factory-written notes are not counted as feedback.
3. After the pickup, `factory:revise` is removed; after the rewrite the job is back in
   `spec_review`, with `factory:spec-review` on the issue.
4. Several rounds in a row work, each with the latest spec and only the new comments.
   `spec_round` in `job.json` goes up by one per round and is shown in `factory status`;
   the history has a `spec_review -> spec` entry per round.
5. `factory:approved` still moves the job to `build`. When `revise` and `approved` are both set,
   `revise` wins (fail closed) and the approval is removed: it was given for the old spec.
6. Removing the trigger label or closing the issue still gives `rejected` (checked first).
7. `factory:revise` without any new human comment: no agent run; the label is removed, the factory
   comments that it found no new feedback, and the job stays in `spec_review`.
8. Reading the comments fails (platform error, bad JSON/time): the job stays in `spec_review`,
   the label stays, a warning goes to stderr, and the next run tries again.
9. The text under a posted spec describes the real procedure: add `factory:approved` to build, or
   write a comment and add `factory:revise` to have the spec reworked, or remove the trigger label to stop.
10. Comments reach the agent only as a file marked UNTRUSTED DATA, inside a fence longer than any
    `~` run in the text, capped in size. State changes depend only on labels.
11. The GitHub adapter has a subcommand `issue-comments <n>`. The Azure DevOps stub documents it as
    not supported (it still exits 2). The fake test platform supports it.
12. The webhook receiver starts a run on `factory:revise` too.
13. `tests/e2e.py` covers at least two revision rounds, the both-labels case and the no-feedback case,
    and passes. `python factory/checks.py` passes.
14. New and changed code has English "Jip and Janneke" comments and docstrings (CLAUDE.md).
    `docs/how-it-works.md` (incl. the flow diagram), `README.md`, `DESIGN.md`, `adapters/README.md`
    and the template are updated.

## Assumptions (no one was available to answer; decided from the issue, intake and code)

- A1. `factory/**` is protected. `factory/factory.yaml` is NOT changed; the `revise` label works
  through `DEFAULTS`. Adding it to `factory/factory.yaml` is a manual follow-up for a human.
- A2. No maximum number of spec rounds: a human starts each round (intake decision).
- A3. The label is removed at pickup (in `step()`), not after the rewrite. This matches how
  `approved` and `changes_requested` work. If the rewrite crashes, the job is `failed` anyway.
- A4. "After the previous spec post" = after the time of the last `-> spec_review` entry in the
  job's history (the spec is posted just before that move). Same rule as `pr_feedback()` uses with
  `-> ready`. Clock skew between the orchestrator and the platform is accepted, as it is there.
- A5. While a job waits in `spec_review`, the only factory comment on the issue is the
  "no new feedback" note. It starts with a fixed marker and is skipped as feedback.
- A6. A revise label on a job in any other state is ignored (like `changes_requested`).
- A7. A revised spec sends the `spec_ready` notification again: it is a new spec that waits for a human.
- A8. The dashboard needs no code change: no new state is added, only a new edge, and the board
  groups jobs by state. `DASH_STATES` stays equal to the `TRANSITIONS` keys.

## Out of scope

- Reacting to comments without the label.
- Inline discussion inside the spec files.
- A real Azure DevOps implementation.
- Changing `factory/factory.yaml` (protected).
