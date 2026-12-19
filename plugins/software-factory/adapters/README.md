# Adapters

The orchestrator never talks to an AI tool or to GitHub directly. It calls an adapter: an executable file.
A customer with a different setup writes one adapter and changes one line in `factory/factory.yaml`.

Lookup order: `<project>/factory/adapters/<kind>/<name>.*` first, then the plugin's own `adapters/`.
Python (`.py`) is the portable choice and runs on Windows, Linux and macOS; the orchestrator starts it with its own interpreter.
`.sh` files are run through `bash`; any other file must be executable.

## Harness adapter (`adapters/harness/<name>.*`)

Runs one agent to completion. Input via environment variables:

| Variable | Meaning |
|---|---|
| `FACTORY_PROMPT_FILE` | file with the full prompt |
| `FACTORY_WORKDIR` | directory to work in (also the current directory) |
| `FACTORY_MODEL` | model name, harness-specific |
| `FACTORY_TOOLS` | comma-separated tool allow-list, harness-specific syntax |
| `FACTORY_OUT` | file the agent must write its result to |
| `FACTORY_ROLE`, `FACTORY_JOB_DIR` | for logging and tests |

Exit 0 means the harness ran. The orchestrator decides whether the result is acceptable: if `FACTORY_OUT`
does not exist afterwards, the job fails. stdout/stderr go to `factory/jobs/<id>/logs/`.

## Platform adapter (`adapters/platform/<name>.*`)

Subcommands, run from the repository root. See `github.py` for the reference implementation.

- `issues <label>` -> JSON `[{number,title,labels}]`
- `issue <n>` -> JSON `{number,title,body,labels,author,state}`
- `comment <n> <file>`, `label <n> add|remove <name>`
- `pr-create <branch> <base> <title> <body-file>` -> prints the URL of a **draft** PR
- `pr-comment <pr-url> <file>`, `ensure-labels <name>...`
- `pr-feedback <pr-url>` -> JSON `[{author,created_at,kind,body,path?}]`: everything people wrote on the PR.
  `kind` is `comment` (conversation), `review` (review body) or `review-comment` (inline, with the file `path`).
  `created_at` is an ISO 8601 time. Used when a human adds the `changes_requested` label to a `ready` job.
- `issue-comments <n>` -> JSON `[{author,created_at,kind,body}]`: the comments on the issue, same shape as
  `pr-feedback` (`kind` is `comment`). Used when a human adds the `revise` label to a job in `spec_review`:
  the comments made after the spec was posted go to the spec-writer as untrusted data. A non-zero exit
  keeps the job waiting, with the label still on the issue, and the next run tries again.
- `pr-auto-merge <pr-url>`: mark the draft PR ready and turn on the platform's auto-merge (GitHub: squash,
  merged once the required checks pass). Only called with `auto_merge: low` for a low-risk job. A non-zero
  exit is harmless: the job still ends `ready` and the issue comment asks the human to merge by hand.

The orchestrator itself only pushes `factory/*` branches and never merges itself. With `auto_merge: low`
in `factory/factory.yaml` it asks the platform to auto-merge the PR of a low-risk job (see `pr-auto-merge`).

## Notify adapter (`adapters/notify/<name>.*`)

Called when something worth reporting happens. Configure with `notify: <name>` in `factory/factory.yaml`. Leave empty (the default) to disable notifications.

```
notify <event> <job_id> <issue_number> <title> <pr_url_or_dash> <detail>
```

| Argument | Example |
|---|---|
| event | `ready`, `spec_ready`, `needs_human`, `failed` |
| job_id | `042-add-dark-mode-support` |
| issue_number | `42` |
| title | `Add dark mode support` |
| pr_url_or_dash | `https://github.com/…/pull/7` or `-` |
| detail | `code=PASS, security=PASS` or error snippet |

`spec_ready` is sent once per spec version, when a spec waits for human sign-off (state `spec_review`). A spec revised on request (label `factory:revise`) is a new version and is announced again. It is not sent again while the job keeps waiting, and not at all when sign-off is not required. Its detail is like `risk=low · issue #12 · add label factory:approved to start the build`.

Exit code is ignored — a failed notification must never kill a job.
A missing adapter, one that cannot start, or one that takes longer than 30 seconds is skipped with a warning.

**Built-in adapters**

| Name | Description |
|---|---|
| `telegram` | Sends a formatted message via the Telegram Bot API. Needs `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in the environment. |
