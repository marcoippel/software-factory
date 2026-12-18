# Plan: notify on `spec_ready` (issue #12)

## Files affected

| File | Change |
|---|---|
| `plugins/software-factory/bin/factory` | `do_spec`: send `spec_ready`; `Ctx.notify()`: docstring + hardening |
| `plugins/software-factory/adapters/notify/telegram.py` | `spec_ready` in `EMOJI`/`HEADLINE`; docstring; `__main__` guard |
| `plugins/software-factory/adapters/README.md` | add `spec_ready` to the event table |
| `tests/fake-notify.py` (new) | fake notify adapter that appends each call to a log file |
| `tests/e2e.py` | new checks for `spec_ready`, no-duplicate, no-sign-off, missing adapter, Telegram format |

No protected path is touched (`.github/workflows/*`, `Dockerfile`, `requirements*.txt`, `factory/**`).

## Technical approach

### 1. Send the event in `do_spec` (FR1–FR4)

At the end of `do_spec`, after the existing `move(ctx, job, "spec_review", ...)`:

```python
if need:
    ctx.notify("spec_ready", job,
               f"risk={job['risk']} · issue #{job['issue']} · "
               f"add label {ctx.labels['approved']} to start the build")
```

Why here and nowhere else: `do_spec` runs once per spec. The `spec_review` branch in `step()`
runs on every `factory run` while the job waits; putting the call there would send it again
each time. The no-sign-off case simply skips the `if`.

Why after `move()`: the new state is saved first (see assumption A3 in spec.md).

### 2. Make `notify()` truly non-raising (FR5, assumption A4)

Wrap the `sh([...], check=False)` call in `try/except (OSError, RuntimeError)`, print a
one-line warning to stderr, and pass `timeout=30`. (`sh` turns a timeout into a
`RuntimeError`.) Update the docstring: event list now `ready`, `spec_ready`, `needs_human`,
`failed`, and say that a timeout or a start error is also swallowed.

### 3. Telegram formatting (FR6)

- `EMOJI["spec_ready"] = "📝"`, `HEADLINE["spec_ready"] = "Spec waiting for approval"`.
- Module docstring: add `spec_ready` to the event list and the "What is a notify adapter" text.
- Replace the bare `main(sys.argv[1:])` with `if __name__ == "__main__": main(sys.argv[1:])`
  so tests can import `build_message`. Behaviour on the command line is unchanged.

### 4. Tests (`tests/e2e.py`)

- New `tests/fake-notify.py`: appends one JSON line `{event, job_id, issue, detail}` to the
  file named in env `FAKE_NOTIFY_LOG`, then **exits 1**. The non-zero exit proves a failing
  adapter does not break jobs (the existing `ready`/`needs_human` expectations must still hold).
- Test setup: copy it to `factory/adapters/notify/fake.py`; add `notify: fake` to the test
  `factory.yaml`; set `FAKE_NOTIFY_LOG` to a file in the temp folder.
- After run 1: each of the 3 jobs has exactly one `spec_ready` line; its detail contains
  `risk=`, `#<n>` and `factory:approved`.
- New "run 1b": run `factory run` again **before** approving. Jobs still in `spec_review`,
  and still exactly one `spec_ready` per job (no duplicate).
- After run 2 (approved): still exactly one `spec_ready` per job.
- No-sign-off case, after the main flow: commit+push a `factory.yaml` with
  `gates: {spec_signoff: high_risk}` (the fake intake always says `RISK: low`), add issue 4,
  run. Issue 4 must go past `spec_review` (to `ready`) and the log must hold no `spec_ready`
  for job `004-…`.
- Missing adapter: switch `notify:` to a name that does not exist, add issue 5 (sign-off
  `always`), run. Job `005-…` must be in `spec_review`, not `failed`.
- Telegram: load `plugins/software-factory/adapters/notify/telegram.py` with `importlib`
  and check `build_message` for `spec_ready` (📝 + headline), for `ready` (✅, unchanged) and
  for an unknown event (ℹ️ + event name as headline).
- The new issues (4, 5) must not break the existing checks that count PRs, score comments
  or dashboard jobs. Run the new cases after those checks (after `test_dashboard`), or adjust
  counts explicitly with a comment.

## Risks

- **Duplicate on crash/retry**: low. A crash after `move()` but before `notify()` gives no
  message (accepted, A3). A crash before `move()` re-runs `do_spec` and sends once.
- **Test ordering**: adding issues to the shared e2e project can change counts in later
  checks. Mitigated by running the new cases last.
- **Pre-existing, not fixed here**: `telegram.py` sends the issue title (untrusted) with
  HTML parse mode without escaping. A title with `<` can make Telegram reject the message
  (the adapter then logs and exits 0). Worth its own issue.
- **Timeout value**: 30 s is a guess; long enough for one HTTP call with the adapter's own
  10 s timeout, short enough not to stall the pipeline.
