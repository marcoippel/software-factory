# Tasks: opt-in auto-merge for low-risk jobs (issue #30)

Do them in order. All new or changed code gets English "Jip and Janneke" comments and docstrings
(CLAUDE.md). Never touch `factory/**`, `.github/workflows/*`, `Dockerfile`, `requirements*.txt`.

1. **Defaults**: add `"auto_merge": "never"` with a comment to `DEFAULTS` in
   `plugins/software-factory/bin/factory`.
2. **Rule**: add `wants_auto_merge(cfg, job)` (strict `== "low"` on both, PR must exist) with a
   docstring explaining fail closed (plan §2).
3. **Call**: add `enable_auto_merge(ctx, job)` (check=False, catches OSError/RuntimeError, returns
   one comment line, warns on stderr) and use it in `finish_ready()` after `pr-comment`; append the
   line to the issue comment. Update `finish_ready()` docstring.
4. **GitHub adapter**: `pr-auto-merge <pr-url>` = `gh pr ready` + `gh pr merge --auto --squash`;
   update module docstring and the `pr-create` comment. Azure stub: docstring mention only.
5. **Template**: `auto_merge: never` with a comment in `plugins/software-factory/templates/factory.yaml`
   (incl. the "no required checks = merges at once" warning).
6. **Fake platform**: `pr-auto-merge` records the URL in `db["auto_merge"]`, un-drafts the PR, and
   fails with exit 1 when `db["auto_merge_fail"]` is set. Update its docstring.
7. **Unit test**: `test_auto_merge_rule()` in `tests/e2e.py` with the table from plan §5; call it from `test()`.
8. **e2e**: default config never auto-merges; `auto_merge: low` job gets auto-merge + comment;
   failing adapter still leaves the job `ready` with the "could not" comment. Keep earlier PR/job
   count assertions valid.
9. **Docs**: `adapters/README.md`, `DESIGN.md`, `README.md`, `docs/how-it-works.md` — name the
   opt-in exception where they say the factory never merges / there is no auto-merge.
10. **Verify**: `python3 tests/e2e.py` and `python factory/checks.py` pass.
