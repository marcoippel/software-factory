---
name: init
description: Set up the software factory in the current repository (config, checks, checklists, labels). Use when the user asks to install or initialise the factory in a project.
---
Set up the software factory in the current git repository.

Python launcher: use `python3`; where that does not exist (Windows), use `py -3` or `python`. Below, `<py>` stands for whichever works.

1. Find out the profile (default `dotnet`), the platform (default `github`) and the harness (default `claude-code`). Ask the user only if it is unclear.
2. Run:
   `<py> "${CLAUDE_PLUGIN_ROOT}/bin/factory" init --profile <profile> --platform <platform> --harness <harness>`
3. Open `factory/checks.py` and fill in this project's real restore, build, test and format/lint commands. Run it on the main branch and make sure it passes. A factory on top of a red main only produces noise.
4. Check that `CLAUDE.md` (or `AGENTS.md`) explains how to set up a fresh checkout, build, and run the tests. The agents carry no project knowledge of their own; they read it there. Add what is missing.
5. Tailor `factory/checklists/*.md` and `protected_paths` in `factory/factory.yaml` to this project.
6. If the project uses Spec Kit and `.specify/` does not exist yet, tell the user to run Spec Kit's init first.
7. Show the user what was created and suggest committing `factory/`. Do not commit or push without being asked.
