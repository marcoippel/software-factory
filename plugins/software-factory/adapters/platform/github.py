#!/usr/bin/env python3
"""Platform adapter: GitHub, through the authenticated `gh` CLI. Run from the repository root.

Contract (see adapters/README.md). Subcommands:
  issues <label>                       JSON list [{number,title,labels}] of open issues with that label
  issue <n>                            JSON {number,title,body,labels,author,state}
  comment <n> <file>                   comment on the issue
  label <n> add|remove <name>
  pr-create <branch> <base> <title> <body-file>   create a DRAFT pull request, print its URL
  pr-comment <pr-url> <file>
  ensure-labels <name>...              create labels if missing
"""
import subprocess
import sys


def gh(*args, quiet=False):
    r = subprocess.run(["gh", *args], stdout=subprocess.DEVNULL if quiet else None)
    if r.returncode:
        sys.exit(r.returncode)


def main(argv):
    cmd, a = (argv[0] if argv else ""), argv[1:]
    if cmd == "issues":
        gh("issue", "list", "--label", a[0], "--state", "open", "--limit", "50", "--json", "number,title,labels")
    elif cmd == "issue":
        gh("issue", "view", a[0], "--json", "number,title,body,labels,author,state")
    elif cmd == "comment":
        gh("issue", "comment", a[0], "--body-file", a[1], quiet=True)
    elif cmd == "label":
        if a[1] == "add":
            gh("issue", "edit", a[0], "--add-label", a[2], quiet=True)
        elif a[1] == "remove":
            gh("issue", "edit", a[0], "--remove-label", a[2], quiet=True)
        else:
            sys.exit("label: add|remove")
    elif cmd == "pr-create":
        gh("pr", "create", "--draft", "--head", a[0], "--base", a[1], "--title", a[2], "--body-file", a[3])
    elif cmd == "pr-comment":
        gh("pr", "comment", a[0], "--body-file", a[1], quiet=True)
    elif cmd == "ensure-labels":
        for label in a:
            gh("label", "create", label, "--force", quiet=True)
    else:
        print(f"unknown subcommand: {cmd}", file=sys.stderr)
        sys.exit(64)


main(sys.argv[1:])
