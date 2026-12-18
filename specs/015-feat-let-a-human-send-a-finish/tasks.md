# Tasks: human feedback loop for `ready` jobs (issue #15)

Do them in order. Every task keeps `python factory/checks.py` and `python3 tests/e2e.py` green.
All new or changed code gets "Jip and Janneke" English comments and docstrings (see CLAUDE.md).
Never edit protected paths (`factory/**`, `.github/workflows/*`, `Dockerfile`, `requirements*.txt`).

1. **State machine** in `plugins/software-factory/bin/factory`: `TRANSITIONS["ready"] = {"build"}`,
   new `REOPEN = {("ready", "build")}`, narrow the terminal check in `move()`. Update the comments,
   the `move()` docstring and the module docstring. (FR1; plan §1)
2. **Label default**: add `changes_requested` to `DEFAULTS["labels"]` and to
   `plugins/software-factory/templates/factory.yaml`, marked "(you)". (FR2)
3. **Round budget**: add `rounds_left(ctx, job)` using `round_base`; use it in `do_gate` and
   `do_review`. (FR7)
4. **Adapter `pr-feedback`** in `adapters/platform/github.py` (captured-output `gh` helper,
   normalised JSON, module docstring contract) and in `adapters/README.md`. (FR5)
5. **Fake platform**: `pr-feedback` returns `db.get("pr_feedback", {}).get(url, [])`; update its docstring.
6. **Feedback helper** `pr_feedback(ctx, job)` in bin/factory: time filter after the last `-> ready`,
   empty-body filter, factory-marker filter. Turn the `Factory result:` and `### Factory scores`
   prefixes into constants used by `finish_ready`, `post_scores` and the filter. (FR5; A2, A3)
7. **Reopen** `reopen_if_requested(ctx, job, info)`: closed/no-label skip, fetch error keeps
   label, empty feedback → comment + remove label, else write `human-feedback-<n>.md`
   (untrusted header, safe fence, 50 000 char cap), set `human_feedback` and `round_base`,
   remove labels, comment, `move(... "build" ...)`. (FR4, FR6)
8. **Wire into `cmd_run`**: list issues with the new label too; call reopen for `ready` jobs
   before `drive()`; leave other states alone. (FR3, FR9)
9. **Builder input** in `do_build`: pass the feedback contents as `extra_prompt` under an
   untrusted-data heading, and the path in the context. Add one rule line to
   `plugins/software-factory/agents/builder.md`. (FR6, FR11)
10. **Webhook**: `FACTORY_CHANGES_REQUESTED_LABEL` in `TRIGGER_LABELS`; update docstrings. (FR10)
11. **e2e: `move()` edges** — load bin/factory via `SourceFileLoader`, assert `ready -> build` is
    allowed and every other edge out of `ready`/`needs_human`/`rejected`/`failed` raises. (AC6)
12. **e2e: full loop** — PR comment + marker comment in `db["pr_feedback"]`, label on issue 1,
    run, check state, history, prompt contents, label removed, PR count, new scores. (AC1–5)
13. **e2e: ignored and empty cases** — label on 002 (`needs_human`) changes nothing; label on 001
    without new comments keeps it `ready`, posts a comment, removes the label. (AC7, AC8)
14. **e2e: webhook** — import `webhook_receiver.py` via `importlib`, assert the new label is in
    `TRIGGER_LABELS`. Update the e2e module docstring (what the test now covers). (AC9)
15. **Docs**: `docs/how-it-works.md` (diagram edge, "Things to know", webhook sentence) and
    `README.md` (usage step, diagram). (FR11)
16. **Final check**: `python3 tests/e2e.py`, `python factory/checks.py`, `git diff --stat main`
    shows no protected path.
