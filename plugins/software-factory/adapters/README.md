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

The orchestrator itself only pushes `factory/*` branches and never merges.
