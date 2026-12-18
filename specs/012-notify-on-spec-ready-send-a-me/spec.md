# Spec: notify on `spec_ready` (issue #12)

## What and why

The factory can send notifications through a notify adapter (for example Telegram).
Today it reports only three events: `ready`, `needs_human` and `failed`.

The factory also stops and waits for a human when a spec needs sign-off. The job then sits
in state `spec_review` until someone adds the label `factory:approved`. Nothing is sent at
that moment. The author has to look at GitHub to find out a spec is waiting, so the pipeline
can sit silently for a long time.

This change adds one new event, `spec_ready`. It is sent once, when a job moves from `spec`
to `spec_review` **and** human sign-off is required.

## Scope

In scope:

- `do_spec` in `plugins/software-factory/bin/factory`: send `spec_ready` once, in the
  sign-off-required branch.
- `Ctx.notify()`: list `spec_ready` in its docstring. Make sure it really never raises
  (see assumption A4).
- `plugins/software-factory/adapters/notify/telegram.py`: own emoji and headline for
  `spec_ready`.
- Docs that list the events: `plugins/software-factory/adapters/README.md` (and
  `docs/how-it-works.md` / `README.md` only if they list notify events; today they do not).
- Tests in `tests/e2e.py` with fake adapters.

Out of scope:

- New events other than `spec_ready`.
- Adding an issue URL to the platform adapters' output.
- Escaping HTML in Telegram messages (pre-existing, see Risks in plan.md).
- The image tag bump in the infra repo (a post-release step outside this repo).
- Anything under the target repo's `factory/` folder (protected).

## Functional requirements

- **FR1** When `do_spec` finds that sign-off is needed, it calls
  `ctx.notify("spec_ready", job, detail)` exactly once, after the job has moved to
  `spec_review` (so the state is saved first).
- **FR2** `detail` holds: the risk level, an issue reference (`issue #<n>`), and a hint
  that the label named in `ctx.labels["approved"]` (default `factory:approved`) starts the
  build. Example: `risk=low · issue #12 · add label factory:approved to start the build`.
- **FR3** When sign-off is not needed, `spec_ready` is not sent.
- **FR4** The waiting/resume branch of `step()` (state `spec_review`) never sends `spec_ready`.
  So re-running `factory run` while the job waits sends nothing new.
- **FR5** A missing adapter, an adapter that exits non-zero, or an adapter that cannot be
  started never raises out of `notify()` and never changes the job's state.
- **FR6** `telegram.py` maps `spec_ready` to its own emoji (📝) and headline
  ("Spec waiting for approval"). Existing events and unknown events keep their current output.

## Acceptance criteria

1. A job that reaches `spec_review` with sign-off required sends exactly one `spec_ready`
   notification; its detail contains the risk level, `#<issue>` and `factory:approved`.
2. A second `factory run` while the job still waits at `spec_review` sends no extra `spec_ready`.
3. With `gates.spec_signoff: high_risk` and a low-risk job, no `spec_ready` is sent.
4. A failing adapter (non-zero exit) and a missing adapter do not break a job.
5. `telegram.build_message("spec_ready", …)` uses 📝 and "Spec waiting for approval";
   `ready`, `needs_human`, `failed` and an unknown event give the same output as before.
6. The `notify()` docstring, the adapter README (event table) and the Telegram module
   docstring list `spec_ready`.
7. `python3 tests/e2e.py` and `python factory/checks.py` pass.
8. All new or changed code has "Jip and Janneke" style comments (CLAUDE.md).

## Assumptions (no one was available to answer questions)

- **A1 Issue link.** The job and the platform output have no issue URL (the GitHub adapter
  asks `gh` only for number, title, body, labels, author, state). Adding a URL would change
  every platform adapter. So the detail uses the issue number (`issue #12`) instead of a
  link. The notify contract already passes the issue number as its own argument.
- **A2 Label name.** The hint uses `ctx.labels["approved"]`, not a hard-coded string, so a
  project that renamed its labels gets the right hint.
- **A3 Order.** The notification is sent after `move(... "spec_review" ...)`. If the process
  dies between the two, the human gets no message but also never a duplicate. We prefer
  "maybe silent" over "maybe twice", because the GitHub comment and label are still there.
- **A4 Non-raising notify.** `notify()` calls `sh(..., check=False)`, which still raises on
  `OSError` (adapter cannot be started) and could hang forever (no timeout). Before, a raise
  in the `ready` path already parked a job as `failed`. Now the call sits in the middle of the
  pipeline, so acceptance criterion 4 needs a small hardening: catch `OSError`/`RuntimeError`
  and pass a timeout (30 seconds). This is a bug fix for the stated criterion, not new scope.
- **A5 Testable Telegram formatting.** `telegram.py` calls `main()` at import time, so a test
  cannot import `build_message`. We add the usual `if __name__ == "__main__":` guard. The
  command-line behaviour stays the same.
- **A6 Emoji/headline.** 📝 and "Spec waiting for approval" (the issue only says "own emoji/title").
