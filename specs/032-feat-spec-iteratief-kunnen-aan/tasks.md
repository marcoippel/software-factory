# Tasks: spec revision loop via `factory:revise` (issue #32)

Do them in order. All new or changed code gets English "Jip and Janneke" comments and docstrings
(CLAUDE.md). Never touch `factory/**`, `.github/workflows/*`, `Dockerfile`, `requirements*.txt`.

1. **Config + state machine** (`plugins/software-factory/bin/factory`): `revise` label in `DEFAULTS`,
   `spec` added to `TRANSITIONS["spec_review"]`, `spec_round: 0` in `new_job()`, reading guide updated (plan §1).
2. **Shared fence helper**: extract `fence_untrusted()` from `write_feedback()` without changing its output (plan §2).
3. **Feedback reading**: `SPEC_NO_FEEDBACK_MARKER`, `spec_feedback()`, `write_spec_feedback()` (plan §2).
4. **Pickup**: `request_spec_revision()` and its call in `step()` before the `approved` check (plan §3).
5. **Rewrite**: `do_spec()` archives the previous version, passes previous spec + feedback as context,
   new footer text, "Revised spec (revision n)" header, commit message (plan §4).
6. **Status**: `spec=<n>` in `cmd_status()` (plan §5).
7. **Adapters**: `issue-comments` in `github.py`; note in the Azure stub; contract in `adapters/README.md` (plan §6).
8. **Fake platform**: `issue-comments` and `issue_comments_fail` in `tests/fake-platform.py` (plan §6).
9. **Prompt / template / webhook**: revision step in `agents/spec-writer.md`; `revise` label in
   `templates/factory.yaml`; `FACTORY_REVISE_LABEL` in `webhook_receiver.py` (plan §7).
10. **Tests**: revision scenario (2 rounds, both labels, no feedback, adapter failure, then approve),
    `test_move_edges`, `test_webhook_labels` (plan §8).
11. **Docs**: `docs/how-it-works.md` (diagram + text), `README.md`, `DESIGN.md` (plan §9).
12. **Verify**: `python3 tests/e2e.py` and `python factory/checks.py` pass. Note in the PR that
    `factory/factory.yaml` should get `revise: "factory:revise"` by hand (protected path).
