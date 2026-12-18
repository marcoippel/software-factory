# Spec: opt-in auto-merge for low-risk jobs (issue #30)

## What

A new, opt-in setting `auto_merge` in `factory/factory.yaml`:

```yaml
auto_merge: low     # low   = ask GitHub to auto-merge the PR of jobs that intake rated risk "low"
                    # never = (default, also when the key is missing) never; today's behaviour
```

When a job reaches `ready` (all gates passed) **and** `auto_merge` is exactly `"low"` **and**
the job's `risk` is exactly `"low"`, the orchestrator asks the platform adapter to turn on
auto-merge for the job's PR (`pr-auto-merge <pr-url>`). On GitHub that means: mark the draft PR
ready for review, then enable auto-merge with the **squash** method. GitHub merges once all
required checks are green. A human can still turn auto-merge off on the PR at any time.

The orchestrator itself still never merges. It only asks the platform to merge later.

## Why

For low-risk jobs the reviewers and the gate have already passed. The manual merge click adds
friction and no value. Projects that want this can opt in; everyone else keeps today's behaviour.

## Acceptance criteria

1. `auto_merge: low` + a job with `risk: low` → `finish_ready()` calls `plat("pr-auto-merge", <pr>)`.
2. `auto_merge: never`, or the key missing → never called; behaviour unchanged.
3. `risk: medium` or `risk: high` → never called, even with `auto_merge: low`.
4. Any other value of `auto_merge` (typo, `true`, `LOW`, …) or of `risk` → never called (fail closed:
   strict equality with the string `"low"`).
5. The GitHub adapter's `pr-auto-merge` marks the draft PR ready and enables auto-merge with squash.
6. A failing `pr-auto-merge` (non-zero exit, adapter that cannot start) does not stop the job: it
   still reaches `ready`, gets the label, the comment and the notification. The failure is
   reported in the issue comment and on stderr.
7. `DEFAULTS` in `bin/factory` and `templates/factory.yaml` both contain `auto_merge: never`.
8. The adapter contract (`adapters/README.md`) documents `pr-auto-merge`. Docs that say "there is no
   auto-merge" / "never merges" are made true again (opt-in exception named).
9. New/changed code is commented in the repo's "Jip and Janneke" style (CLAUDE.md).
10. `python3 tests/e2e.py` passes and covers low/low, low/never (default), medium/low, high/low and
    a failing adapter call.

## Assumptions (no one was available to ask)

- A1. Paths in the issue are wrong; the real files are under `plugins/software-factory/` (as intake said).
  The repo's own `factory/factory.yaml` is protected and is **not** edited; the merged default covers it.
- A2. The issue's endpoint `.../pulls/{n}/ccr/auto_merge` does not exist. We use `gh pr ready <url>`
  followed by `gh pr merge <url> --auto --squash` (the documented way; it uses the GraphQL
  `enablePullRequestAutoMerge` mutation underneath).
- A3. GitHub refuses auto-merge on a **draft** PR. Since the factory always opens drafts (and the issue
  title says "auto-merge draft PR"), the adapter first marks the PR ready. Opting in to `auto_merge: low`
  is taken as consent for that.
- A4. The call is placed after the PR summary comment and **before** the issue comment/label/move to
  `ready`, so the issue comment can say whether auto-merge was turned on. It is still after every
  gate, so no job that failed a gate can reach it. (The issue says "after the existing steps"; the
  intent — only on success, never breaking the flow — is kept.)
- A5. Azure DevOps adapter is a stub that already exits 2 for every subcommand. With the fail-safe
  call in A6 that is a clear, non-crashing "not supported". Only its docstring gets a mention.
- A6. Failures are swallowed the same way `notify()` does it: `check=False` plus catching `OSError`
  and `RuntimeError`.
- A7. When a job is reopened (`changes_requested`) and becomes `ready` again, the same rule runs again.
  Enabling auto-merge twice is harmless.
- A8. Values are compared exactly (`== "low"`); no lower-casing. Intake already normalises `risk`.

## Out of scope

- Auto-merge for `medium` risk; extra conditions such as "no security surface".
- Merge methods other than squash, or making the method configurable.
- Implementing the Azure DevOps adapter.
- Changing branch protection or required checks on GitHub.
