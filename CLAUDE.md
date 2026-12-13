# Instructions for working in this repo

## Code comments: "Jip and Janneke" style, in English

All code must be generously commented so that an experienced developer who is new to the subject can follow it. Write the comments in **English**, in plain, simple language ("Jip en Janneke" level).

- **Say why, not only what.** Explain the reason behind a step, not just a restatement of the line.
- **Short sentences.** One idea per sentence. Avoid jargon; if a technical term is needed, explain it once in plain words, ideally with a comparison to something a developer already knows (e.g. "a worktree is a second checkout of the same repo").
- **Every module, class and function gets a docstring** saying what it is for, what goes in and out, and what happens when it fails.
- **Add a reading guide at the top of larger files** (what the sections are and in which order to read them).
- **Comment the non-obvious:** safety choices (fail closed, protected paths, untrusted input), ordering that matters, magic numbers, and anything that would surprise a newcomer.
- **Keep comments true.** When you change code, update its comments in the same change. Never leave a comment that describes old behaviour.
- Applies to all code in the repo: the orchestrator (`bin/factory`), adapters, profile checks, tests and scripts. Prompts and docs are already prose and are not affected.
- A comment-only change must not change behaviour. Verify with the end-to-end test (`python3 tests/e2e.py`, or `py tests/e2e.py` on Windows).
