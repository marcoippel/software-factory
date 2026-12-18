# Tasks: notify on `spec_ready` (issue #12)

Do them in order. Every task keeps `python factory/checks.py` and `python3 tests/e2e.py` green.
All new or changed code gets "Jip and Janneke" English comments and docstrings (see CLAUDE.md).

1. **Harden `Ctx.notify()`** in `plugins/software-factory/bin/factory`: wrap the adapter call
   in `try/except (OSError, RuntimeError)` with a stderr warning, pass `timeout=30`, and update
   the docstring (event list incl. `spec_ready`; timeouts/start errors are swallowed too).
   (spec FR5, A4; plan §2)
2. **Send `spec_ready` in `do_spec`**: after `move(... "spec_review" ...)`, inside `if need:`,
   call `ctx.notify("spec_ready", job, detail)` with risk, `issue #<n>` and the
   `ctx.labels["approved"]` hint. Update the `do_spec` docstring; add a comment why the call
   is here and not in `step()`. (FR1–FR4; plan §1)
3. **Telegram adapter**: add `spec_ready` to `EMOJI` (📝) and `HEADLINE` ("Spec waiting for
   approval"), update the module docstring, add the `if __name__ == "__main__":` guard. (FR6, A5)
4. **Adapter README**: add `spec_ready` to the event row of the notify table in
   `plugins/software-factory/adapters/README.md`, with one sentence on when it is sent.
   Check `README.md` and `docs/how-it-works.md`; only edit them if they list notify events.
5. **Fake notify adapter** `tests/fake-notify.py`: append one JSON line per call to
   `$FAKE_NOTIFY_LOG`, then exit 1. Docstring explains why it fails on purpose.
6. **e2e: wire it in** — copy to `factory/adapters/notify/fake.py`, add `notify: fake` to the
   test config, set `FAKE_NOTIFY_LOG`; add a small helper that reads the log and counts events
   per job.
7. **e2e: exactly once + no duplicate** — after run 1 one `spec_ready` per job with the right
   detail; a second run before approval keeps jobs in `spec_review` and the count at one;
   after run 2 still one.
8. **e2e: no sign-off** — at the end (after `test_dashboard`), commit+push a config with
   `spec_signoff: high_risk`, add issue 4, run; job 004 goes past `spec_review` and has no
   `spec_ready`.
9. **e2e: missing adapter** — switch `notify:` to a non-existent name, add issue 5 with
   `spec_signoff: always`, run; job 005 is in `spec_review`, not `failed`.
10. **e2e: Telegram format** — import `telegram.py` via `importlib`; check `spec_ready`,
    `ready` and an unknown event.
11. **Final check**: run `python3 tests/e2e.py` and `python factory/checks.py`; confirm no
    protected path changed (`git diff --stat main`).
