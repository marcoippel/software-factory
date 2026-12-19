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
  pr-auto-merge <pr-url>               mark the draft PR ready and turn on GitHub auto-merge (squash).
                                       Only called when the project set `auto_merge: low` and the
                                       job is low risk. GitHub merges once the required checks pass.
  pr-feedback <pr-url>                 JSON list [{author,created_at,kind,body,path?}] of everything
                                       people wrote on the PR: conversation comments (kind "comment"),
                                       review bodies ("review") and inline review comments
                                       ("review-comment", these also carry the file `path`)
  issue-comments <n>                   JSON list [{author,created_at,kind,body}] of the comments
                                       on the issue (kind is always "comment"). Same shape as
                                       pr-feedback. Used when a human adds the `revise` label to
                                       a job whose spec waits for approval.
  ensure-labels <name>...              create labels if missing

Exit code: 0 on success, the `gh` exit code when `gh` fails, 64 for an unknown subcommand.
"""
import json
import re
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


def gh_out(*args) -> str:
    """Run `gh` and return its stdout as text, instead of passing it straight through.

    Needed when we must reshape gh's answer before printing it (pr-feedback).
    gh's error messages still go to stderr. If gh fails we stop with its exit code.
    """
    r = subprocess.run(["gh", *args], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    if r.returncode:
        sys.exit(r.returncode)
    return r.stdout


def pr_feedback(url: str) -> list:
    """Collect what people wrote on a pull request, in one normalised shape.

    GitHub keeps this in three places, and each uses its own field names:
      - conversation comments and review bodies come from `gh pr view --json`
        (camelCase: createdAt / submittedAt, author.login);
      - inline review comments (on a line of code) come from the REST API
        (snake_case: created_at, user.login, path).
    We turn all of them into {author, created_at, kind, body} (+ path for inline ones),
    so the orchestrator does not need to know these GitHub details.
    The URL must look like https://github.com/<owner>/<repo>/pull/<number>; anything
    else stops with exit code 2.
    """
    m = re.match(r"https?://[^/]+/([^/]+)/([^/]+)/pull/(\d+)", url)
    if not m:
        print(f"pr-feedback: not a pull request URL: {url}", file=sys.stderr)
        sys.exit(2)
    owner, repo, number = m.groups()
    view = json.loads(gh_out("pr", "view", url, "--json", "comments,reviews") or "{}")
    login = lambda a: (a or {}).get("login") or ""  # a deleted user has no author object
    out = [{"author": login(c.get("author")), "created_at": c.get("createdAt"),
            "kind": "comment", "body": c.get("body") or ""} for c in view.get("comments") or []]
    out += [{"author": login(r.get("author")), "created_at": r.get("submittedAt"),
             "kind": "review", "body": r.get("body") or ""} for r in view.get("reviews") or []]
    # --paginate fetches every page. With --jq, gh prints one compact JSON object per
    # line, even across pages, which is easier to read back than glued-together arrays.
    inline = gh_out("api", f"repos/{owner}/{repo}/pulls/{number}/comments", "--paginate",
                    "--jq", ".[] | {author: .user.login, created_at: .created_at, body: .body, path: .path}")
    for line in inline.splitlines():
        if line.strip():
            c = json.loads(line)
            out.append({"author": c.get("author") or "", "created_at": c.get("created_at"),
                        "kind": "review-comment", "body": c.get("body") or "", "path": c.get("path")})
    return out


def issue_comments(number: str) -> list:
    """Collect the comments on an issue, in the same shape as pr_feedback().

    `gh issue view --json comments` uses GitHub's own camelCase names (createdAt,
    author.login). We turn each comment into {author, created_at, kind, body}, so the
    orchestrator reads issue comments and PR feedback in one way. If gh fails we stop
    with its exit code (see gh_out), and the orchestrator keeps the job waiting.
    """
    view = json.loads(gh_out("issue", "view", number, "--json", "comments") or "{}")
    login = lambda a: (a or {}).get("login") or ""  # a deleted user has no author object
    return [{"author": login(c.get("author")), "created_at": c.get("createdAt"),
             "kind": "comment", "body": c.get("body") or ""} for c in view.get("comments") or []]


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
        # Always a DRAFT: a human has to mark it ready and merge it. The factory never merges
        # itself. The one opt-in exception is pr-auto-merge below (GitHub merges, not us).
        # gh prints the PR URL on stdout; the orchestrator keeps the last line.
        gh("pr", "create", "--draft", "--head", a[0], "--base", a[1], "--title", a[2], "--body-file", a[3])
    elif cmd == "pr-comment":
        gh("pr", "comment", a[0], "--body-file", a[1], quiet=True)
    elif cmd == "pr-auto-merge":
        # GitHub cannot auto-merge a draft PR, so first mark it "ready for review".
        # The project opted in with `auto_merge: low`; that counts as consent for this step.
        gh("pr", "ready", a[0], quiet=True)
        # --auto: GitHub waits for the required checks, then merges. A human can turn it off
        # on the PR. Careful: on a repo WITHOUT required checks GitHub may merge right away.
        # If "Allow auto-merge" is off in the repo settings, gh fails and we exit with its code;
        # the orchestrator then asks the human to merge by hand.
        gh("pr", "merge", a[0], "--auto", "--squash", quiet=True)
    elif cmd == "pr-feedback":
        # Our own JSON (not gh's), so the orchestrator gets the same shape on every platform.
        print(json.dumps(pr_feedback(a[0])))
    elif cmd == "issue-comments":
        # Our own JSON (not gh's), like pr-feedback, so every platform gives the same shape.
        print(json.dumps(issue_comments(a[0])))
    elif cmd == "ensure-labels":
        # --force makes this safe to run again: it updates a label that exists instead of failing.
        for label in a:
            gh("label", "create", label, "--force", quiet=True)
    else:
        # 64 is the conventional "usage error" exit code.
        print(f"unknown subcommand: {cmd}", file=sys.stderr)
        sys.exit(64)


main(sys.argv[1:])
