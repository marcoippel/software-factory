# Plan: opt-in auto-merge for low-risk jobs (issue #30)

All paths below are relative to the repo root. Never touch `factory/**`, `.github/workflows/*`,
`Dockerfile`, `requirements*.txt`.

## 1. Config

- `plugins/software-factory/bin/factory` `DEFAULTS` (~line 97): add
  `"auto_merge": "never",  # never | low. low = ask the platform to auto-merge PRs of low-risk jobs`.
- `plugins/software-factory/templates/factory.yaml`: add after `gates:` a short commented block
  `auto_merge: never  # never | low ...` that explains: low = GitHub merges the PR of a low-risk job
  (squash) once required checks pass; a human can switch it off on the PR.

## 2. Orchestrator (`plugins/software-factory/bin/factory`)

- New small pure helper, next to `finish_ready()`:

  ```python
  def wants_auto_merge(cfg: dict, job: dict) -> bool:
      return cfg.get("auto_merge") == "low" and job.get("risk") == "low" and bool(job.get("pr"))
  ```
  Strict equality = fail closed: missing key, typo, `True`, `None`, medium/high risk all give False.
  Docstring explains why.

- New helper `enable_auto_merge(ctx, job) -> str` that calls
  `ctx.plat("pr-auto-merge", job["pr"], check=False)` inside `try/except (OSError, RuntimeError)`.
  It returns one line for the issue comment:
  - exit 0 → "Auto-merge is on: GitHub merges this PR (squash) once the required checks pass. Turn it off on the PR to stop it."
  - otherwise → "Auto-merge could not be turned on (<short stderr tail>). Please merge by hand."
    and prints a warning to stderr. Never raises.

- `finish_ready()`: after `pr-comment`, if `wants_auto_merge(ctx.cfg, job)`, call
  `enable_auto_merge()` and append its line to the `say(...)` text. Wording of `say` stays
  "Draft PR ready…" when off. Update the docstring: the human reviews and merges, unless
  `auto_merge: low` and risk low, in which case GitHub merges after the checks.

## 3. GitHub adapter (`plugins/software-factory/adapters/platform/github.py`)

- New subcommand `pr-auto-merge <pr-url>`:
  1. `gh("pr", "ready", a[0], quiet=True)` – GitHub cannot auto-merge a draft.
  2. `gh("pr", "merge", a[0], "--auto", "--squash", quiet=True)`.
  Errors exit with gh's code (existing `gh()` behaviour). Add it to the module docstring contract,
  and update the `pr-create` comment ("The factory never merges" → never merges itself; see pr-auto-merge).
- `azure-devops.py`: docstring only — mention `pr-auto-merge` is not supported yet (the stub already exits 2).

## 4. Fake platform (`tests/fake-platform.py`)

- `pr-auto-merge <url>`: if `db.get("auto_merge_fail")` → print an error to stderr, exit 1.
  Otherwise append `<url>` to `db["auto_merge"]`, set that PR's `"draft": False`, save.
  Docstring updated.

## 5. Tests (`tests/e2e.py`)

- Unit-style `test_auto_merge_rule()` via `load_orchestrator()`: table of
  (`auto_merge`, `risk`, `pr`) → expected bool for `wants_auto_merge`:
  low/low → True; never/low, missing/low, "LOW"/low, True/low → False; low/medium, low/high,
  low/None, low/missing → False; low/low with no pr → False.
- Integration in the late "notification edge cases" area (fake intake always says `risk: low`):
  - Default config (issues 1, 4 …): assert `db.get("auto_merge", [])` is empty → AC2.
  - `set_config(... "auto_merge: low\n")` + new issue → job `ready`, its PR URL in `db["auto_merge"]`,
    issue comment contains "Auto-merge is on" → AC1.
  - Same config with `auto_merge_fail: true` in the db + new issue → job still `ready`, label set,
    comment says "could not be turned on" → AC6.
  - Medium/high risk is covered by the unit table, because the fake intake always says `low`.
  Place the new issues so existing counts (PRs, jobs) checked earlier are not disturbed — add them
  after `test_human_feedback` or adjust carefully; check every assertion that counts PRs/jobs.
- Check the dashboard/other tests that list config keys or job counts still pass.

## 6. Docs (keep them true, small edits)

- `plugins/software-factory/adapters/README.md`: add `pr-auto-merge <pr-url>` to the list; change
  "never merges" to "never merges itself; with `auto_merge: low` it asks the platform to auto-merge".
- `DESIGN.md` line 8 ("There is no auto-merge"), `README.md` (~line 164), `docs/how-it-works.md`
  (lines ~53, ~153): one clause each naming the opt-in exception. README config section: one line on
  `auto_merge` if config options are listed there.

## Risks

- Repo without required checks / branch protection: `gh pr merge --auto` may merge **at once**
  instead of waiting. Documented in the template comment.
- Repo with "Allow auto-merge" off: the call fails; handled as A6 (job still ready, human told).
- `gh pr ready` succeeded but enabling auto-merge failed: PR is no longer a draft. Acceptable; the
  comment says to merge by hand.
- It weakens the "human merges" gate for low-risk jobs. Mitigated by opt-in default `never`.
