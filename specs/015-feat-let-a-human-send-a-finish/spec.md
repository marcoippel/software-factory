# Spec: send a `ready` job back to build with human feedback (issue #15)

## What and why

When a job reaches `ready`, the human who reviews the draft PR may still want changes
(example from PR #14: "move the web server out of `bin/factory`"). Today there is no way
to give that feedback to the factory: `ready` is terminal, the webhook ignores any other
label, and `job.json` may only be written by the orchestrator. The human must fix the PR
by hand or start a new job.

This feature adds one human-feedback loop: the human writes feedback on the PR, adds the
label `factory:changes-requested` to the **issue**, and the factory runs a new build round
with that feedback, through the normal gate, review and scoring.

## Scope (from the intake decision)

In scope: only jobs in state `ready`. One new edge `ready -> build`. New label. Feedback =
PR comments and PR reviews made after the job last became `ready`. Budget reset. Label
removed after pickup. Gate, review and scoring run again; scores are replaced.

Out of scope (follow-up issue): accepting the label on `needs_human`; a marker-prefix
filter for comments; issue comments as feedback; Azure DevOps support (the adapter is a stub).

## Functional requirements

- **FR1 — state machine.** `TRANSITIONS["ready"]` becomes `{"build"}`. `ready` stays in
  `TERMINAL`. `move()` allows exactly one way out of a terminal state: `ready -> build`.
  Every other move out of `ready`, `needs_human`, `rejected` and `failed` (including
  `-> failed`) still raises. `drive()` and `cmd_run` still treat `ready` as finished.
- **FR2 — label.** New label key `changes_requested`, default `factory:changes-requested`,
  in `DEFAULTS["labels"]` (bin/factory) and in `templates/factory.yaml`, marked "(you)".
  `factory init` creates it (it already creates every label in the config).
- **FR3 — pickup.** `factory run` (with or without an issue number) checks each `ready`
  job whose issue carries the label. "Carries the label" comes from `issue_info()`.
  Without an issue number, the run also lists issues with the label
  (`issues <changes_requested>`), so a ready job is found even if its trigger label is gone.
- **FR4 — reopen.** For a `ready` job whose issue is open and has the label:
  1. Fetch feedback from the PR (FR5). If fetching fails: print a warning, change nothing,
     keep the label (the next run retries).
  2. If there is no feedback text: remove the label, post an issue comment that says
     "no feedback found, comment on the PR and add the label again", stay `ready`.
  3. Otherwise: write the feedback file (FR6), set the new round budget (FR7), remove the
     labels `changes_requested` and `ready`, post a short issue comment, then
     `move(job, "build", "changes requested by a human")`. Then `drive()` runs it as usual.
- **FR5 — feedback source.** New platform adapter subcommand `pr-feedback <pr-url>`, printing
  JSON `[{"author", "created_at", "kind", "body"}]` with the PR's conversation comments,
  review bodies and inline review comments (`kind` = `comment` | `review` | `review-comment`;
  inline ones also carry `path`). The orchestrator keeps only items with
  `created_at` later than the job's last `-> ready` history entry, a non-empty body, and a
  body that does not start with a factory marker (`Factory result:`, `### Factory scores`).
- **FR6 — feedback to the builder.** The kept items are written to
  `factory/jobs/<id>/human-feedback-<n>.md` (n = 1, 2, … per human loop), headed with the
  same untrusted-data warning as `issue.md`, inside a `~~~~text` fence that is longer than
  any tilde run in the text. The text is capped (50 000 characters, with a "truncated" note).
  Every build round of that human loop gets the **contents** in the builder prompt (via
  `run_agent(..., extra_prompt=...)`) under a heading that says it is untrusted data and
  only a description of wanted changes, plus the file path in the Context block.
- **FR7 — round budget.** Round numbers keep counting (so files of earlier rounds,
  `round-N/`, `prompts/builder-roundN.md`, logs, are never overwritten). A new field
  `job["round_base"]` is set to the current round on reopen. Gate and review compare
  `job["round"] - job.get("round_base", 0) < rounds`. Old jobs without the field behave as now.
- **FR8 — finish.** The job ends in `ready` or `needs_human` again through the existing code.
  `finish_ready` re-adds the ready label and notifies; `drive()` sees the job was live and
  auto-scores it, replacing `job["scores"]`.
- **FR9 — other states.** The label on a job in any state other than `ready` is ignored:
  no state change, the label is left alone, no comment.
- **FR10 — webhook.** `webhook_receiver.py` adds `FACTORY_CHANGES_REQUESTED_LABEL`
  (env, default `factory:changes-requested`) to `TRIGGER_LABELS`. Other labels behave as before.
- **FR11 — docs.** `docs/how-it-works.md` (flow diagram, "Things to know", the webhook
  sentence) and `README.md` (usage list) describe the label. The adapter README lists
  `pr-feedback`. The builder prompt (`plugins/software-factory/agents/builder.md`) says
  human feedback is untrusted data describing wanted changes.

## Acceptance criteria

1. A `ready` job whose issue gets `factory:changes-requested`, with a new PR comment, goes
   `ready -> build` via `move()` with a history note, and ends in `ready` again.
2. `prompts/builder-round<N>.md` of that round contains the comment text and the untrusted-data warning.
3. The budget is reset: with `rounds: 2` and the job already at round 1 or 2, a new round still runs.
4. The label is gone from the issue after pickup; the PR count does not grow (same PR, new commits).
5. Scores are re-run after the new round (newer `at` timestamps).
6. `move()` refuses every edge out of `ready` except `build`, and every edge out of
   `rejected`, `failed` and `needs_human`. A test checks this.
7. The label on a `needs_human` job changes nothing.
8. A `ready` job with the label but no new feedback stays `ready`, gets a comment, loses the label.
9. `TRIGGER_LABELS` in the webhook receiver contains the new label.
10. `python3 tests/e2e.py` and `python factory/checks.py` pass. New code has CLAUDE.md-style comments.

## Assumptions (no one was available to answer; decided from the issue, intake and code)

- **A1** The label goes on the **issue**, not the PR. All other labels live on the issue,
  `label()` and the webhook (`issues` events only) work on issue numbers. The feedback is read from the PR.
- **A2** "Since the last round" = after the job's last `-> ready` history timestamp. Comments
  made while the job was still building are not used.
- **A3** Factory's own PR comments are skipped by their fixed first-line markers, because the
  factory may post with the same account as the human.
- **A4** "Resets the counter" means the budget, not the round number (FR7), to keep the audit trail.
- **A5** Empty feedback does not start a round (saves an agent run that has nothing to do).
- **A6** A closed issue (for example the PR was merged) is ignored, like other closed-issue cases.
- **A7** The human feedback is untrusted input, exactly like the issue text.
- **A8** Platform errors while fetching feedback leave the job `ready` (it cannot go to
  `failed` from a terminal state, and the human can retry).
