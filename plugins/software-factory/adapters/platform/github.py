#!/usr/bin/env python3
"""Platform adapter: GitHub, through the authenticated `gh` CLI. Run from the repository root.

What is an adapter? The orchestrator (bin/factory) never talks to GitHub itself.
It calls this small script with a subcommand, like "comment 12 file.md".
To support another platform, write another script with the same subcommands.
The orchestrator reads JSON from stdout where noted below, so keep stdout clean.

Contract (see adapters/README.md). Subcommands:
  issues <label>                       JSON list [{number,title,labels}] of open issues with that label
  issue <n>                            JSON {number,title,body,labels,author,state}
  comment <n> <file>                   comment on the issue
  label <n> add|remove <name>
  pr-create <branch> <base> <title> <body-file>   create a DRAFT pull request, print its URL
  pr-comment <pr-url> <file>
  ensure-labels <name>...              create labels if missing

Exit code: 0 on success, the `gh` exit code when `gh` fails, 64 for an unknown subcommand.
"""
import subprocess
import sys


def gh(*args, quiet=False):
    """Run `gh` with the given arguments.

    quiet=False: gh's output goes straight to our stdout. That is how the JSON
    of "issues" and "issue", and the PR URL of "pr-create", reach the orchestrator.
    quiet=True: hide gh's output, so that stdout stays clean for commands that
    have nothing to return.
    If gh fails we stop with the same exit code, so the orchestrator notices.
    """
    r = subprocess.run(["gh", *args], stdout=subprocess.DEVNULL if quiet else None)
    if r.returncode:
        sys.exit(r.returncode)


def main(argv):
    # cmd = the subcommand, a = its arguments (a[0] is the first argument).
    cmd, a = (argv[0] if argv else ""), argv[1:]
    if cmd == "issues":
        # Open issues carrying the trigger label. Capped at 50 per run.
        gh("issue", "list", "--label", a[0], "--state", "open", "--limit", "50", "--json", "number,title,labels")
    elif cmd == "issue":
        # One issue in full: the orchestrator needs the body, the labels and the open/closed state.
        gh("issue", "view", a[0], "--json", "number,title,body,labels,author,state")
    elif cmd == "comment":
        # --body-file avoids shell-quoting problems with long or odd text.
        gh("issue", "comment", a[0], "--body-file", a[1], quiet=True)
    elif cmd == "label":
        if a[1] == "add":
            gh("issue", "edit", a[0], "--add-label", a[2], quiet=True)
        elif a[1] == "remove":
            gh("issue", "edit", a[0], "--remove-label", a[2], quiet=True)
        else:
            sys.exit("label: add|remove")
    elif cmd == "pr-create":
        # Always a DRAFT: a human has to mark it ready and merge it. The factory never merges.
        # gh prints the PR URL on stdout; the orchestrator keeps the last line.
        gh("pr", "create", "--draft", "--head", a[0], "--base", a[1], "--title", a[2], "--body-file", a[3])
    elif cmd == "pr-comment":
        gh("pr", "comment", a[0], "--body-file", a[1], quiet=True)
    elif cmd == "ensure-labels":
        # --force makes this safe to run again: it updates a label that exists instead of failing.
        for label in a:
            gh("label", "create", label, "--force", quiet=True)
    else:
        # 64 is the conventional "usage error" exit code.
        print(f"unknown subcommand: {cmd}", file=sys.stderr)
        sys.exit(64)


main(sys.argv[1:])
