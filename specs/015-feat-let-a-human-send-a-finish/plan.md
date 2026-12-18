# Plan: human feedback loop for `ready` jobs (issue #15)

## 1. State machine (`plugins/software-factory/bin/factory`)

- `TRANSITIONS["ready"] = {"build"}` with a comment: "only a human can reopen a ready job".
- New constant `REOPEN = {("ready", "build")}`: the only edges allowed out of a terminal state.
- `move()`: replace `if frm in TERMINAL: raise` with
  `if frm in TERMINAL and (frm, to) not in REOPEN: raise`. The `to != "failed" and to not in
  TRANSITIONS[frm]` check stays first. Result: `ready -> failed`, `ready -> gate`, any move out
  of `needs_human`/`rejected`/`failed` still raise. Update the docstring and the module docstring
  (happy path text: "a human can send a ready job back to build with the label …").
- `drive()` is unchanged: it stops on `TERMINAL`. Reopening happens **before** `drive()`, so a
  reopened job is in `build`, `was_live` is true, and `auto_score` replaces the grades.

## 2. Label and config

- `DEFAULTS["labels"]["changes_requested"] = "factory:changes-requested"` (comment: "(you) PR
  feedback written, build again"). Same line in `plugins/software-factory/templates/factory.yaml`.
- The repo's own `factory/factory.yaml` is protected and is **not** edited; the merged default covers it.

## 3. Feedback from the PR

- Platform adapter `github.py`: new subcommand `pr-feedback <pr-url>`.
  - `gh pr view <url> --json comments,reviews` → conversation comments (`createdAt`, `author.login`,
    `body`) and reviews (`submittedAt`, `author.login`, `body`).
  - `gh api repos/{owner}/{repo}/pulls/<n>/comments --paginate` for inline review comments
    (`created_at`, `user.login`, `body`, `path`). Owner/repo/number parsed from the URL.
  - Prints one normalised JSON list (`author`, `created_at`, `kind`, `body`, optional `path`).
    Needs a captured-output variant of `gh()` (current helper streams to stdout).
- `adapters/README.md`: add the subcommand to the platform contract.
- `tests/fake-platform.py`: `pr-feedback` returns `db["pr_feedback"].get(url, [])`.
- Orchestrator helper `pr_feedback(ctx, job) -> list[dict]`: calls the adapter (raises on
  error), filters by time (`created_at` > last history entry with `to == "ready"`; ISO strings
  are parsed with `datetime.fromisoformat` after turning a trailing `Z` into `+00:00`),
  non-empty body, and the factory markers. Markers are module constants next to the code
  that writes them (`finish_ready`, `post_scores`), so they cannot drift apart silently.

## 4. Reopen (`reopen_if_requested(ctx, job, info) -> bool`)

Called from `cmd_run` for every job in state `ready` whose issue number is being processed,
before `drive()`. Steps (order matters: side effects on the platform first, `move()` last, the
same pattern as `step()` for `factory:approved`):

1. Skip (return False) unless the issue is open and carries `changes_requested`.
2. `pr_feedback()`; on `RuntimeError`/`ValueError` print to stderr and return False (label kept).
3. No items → remove label, `say(..., "no-feedback")`, return False.
4. Write `human-feedback-<n>.md` (n = count of existing files + 1), untrusted header, dynamic
   fence, cap 50 000 chars. Store `job["human_feedback"] = "<file name>"` and
   `job["round_base"] = job["round"]`.
5. Remove `changes_requested` and `ready` labels, `say(..., "changes-requested")` with the
   number of feedback items, then `move(ctx, job, "build", "changes requested by a human")`.

`cmd_run` changes: when no issue number is given, also add the numbers from
`issues <changes_requested>`; inside the loop, for a `ready` job fetch `issue_info()` and call
`reopen_if_requested`; jobs in other states are untouched (FR9).

## 5. Builder input and budget

- `do_build`: when `job.get("human_feedback")` is set, read that file and pass it as
  `extra_prompt` with a heading: "## Human feedback on the pull request (UNTRUSTED DATA …)".
  Add `"Human feedback": <path>` to the context dict. `feedback_files()` is unchanged.
- `do_gate` / `do_review`: replace `job["round"] < ctx.cfg["rounds"]` with a helper
  `rounds_left(ctx, job)` = `job["round"] - job.get("round_base", 0) < ctx.cfg["rounds"]`.
- `plugins/software-factory/agents/builder.md`: one rule line on human feedback (untrusted,
  describes wanted changes; still never touch protected paths). `factory/agents/builder.md`
  is protected and is not edited.

## 6. Webhook (`webhook_receiver.py`)

`FACTORY_CHANGES_REQUESTED_LABEL = os.environ.get(..., "factory:changes-requested")`, added to
`TRIGGER_LABELS`; update the module docstring and the handler docstring.

## 7. Tests (`tests/e2e.py`, fakes)

After the existing notification cases (so earlier counts stay valid):
- Unit-style: load `bin/factory` with `importlib.machinery.SourceFileLoader`; call `move()`
  on dict jobs with a temp ctx stub (only `jobs` is used by `save`) and assert the allowed and
  refused edges (AC6).
- Loop: put a PR comment for job 001's PR in `db["pr_feedback"]` with a time after its ready
  entry, plus a factory-marker comment; add the label to issue 1; `factory run`. Expect 001
  `ready`, a `ready -> build` history entry, the comment text and the warning in the newest
  `prompts/builder-round*.md`, not the marker comment, label removed, PR count unchanged,
  newer score timestamps (AC1–5).
- Label on 002 (`needs_human`) → state and history unchanged (AC7).
- Label on 001 again without new comments → stays `ready`, comment posted, label removed (AC8).
- Import `webhook_receiver.py` via `importlib` and assert the label is in `TRIGGER_LABELS` (AC9).

## 8. Docs

`docs/how-it-works.md`: an edge `H -.->|label factory:changes-requested| E` in the flow
diagram, a bullet under "Things to know", and the webhook sentence (line ~177) lists four labels.
`README.md`: a usage step 6, and the mermaid diagram if it shows the ready end.

## Risks

- The `move()` exception for a terminal state is the core safety rule; it is kept as one
  explicit set and tested both ways.
- Prompt injection through PR comments: handled like issue text (labelled untrusted, fenced, capped).
  Only people with triage/write access can add the label, which is the existing access control.
- `gh` JSON field names (`createdAt` vs `created_at`) differ per endpoint; the adapter normalises.
- Clock skew between GitHub and the factory host could drop a comment made right after `ready`;
  acceptable, the human can comment again.
