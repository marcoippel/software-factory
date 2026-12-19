#!/usr/bin/env python3
"""Fake platform adapter for tests: a JSON file instead of GitHub.

It speaks the same subcommands as adapters/platform/github.py, but keeps all
issues, comments and pull requests in one JSON file. The path of that file
comes from the FAKE_DB environment variable. The test can read the file
afterwards to check what the orchestrator did (for example: are all PRs drafts?).

`pr-feedback <pr-url>` answers with the list the test put in db["pr_feedback"][<pr-url>]
(an empty list when there is none), so the test controls what "a human wrote on the PR".

`issue-comments <n>` answers with the list the test put in db["issue_comments"][<n>]
(an empty list when there is none), so the test controls what "a human wrote on the issue".
The factory's own comments (db["comments"]) are not in that list: the test adds what it needs.
When the test set db["issue_comments_fail"], it fails with exit 1 instead, to play "GitHub is down".

`pr-auto-merge <pr-url>` appends the URL to db["auto_merge"] and marks that PR as no longer
a draft (like `gh pr ready`). When the test set db["auto_merge_fail"], it fails with exit 1
instead, so the test can check that a failing adapter does not break the job.
"""
import json, os, sys

path = os.environ["FAKE_DB"]
db = json.load(open(path))  # {"issues": {...}, "comments": [...], "prs": [...]}
cmd, a = sys.argv[1], sys.argv[2:]  # subcommand and its arguments


def save():
    """Write the changed 'database' back to disk (every changing command calls this)."""
    json.dump(db, open(path, "w"))


if cmd == "issues":
    # Open issues that carry the label in a[0], shaped like `gh issue list --json` output.
    print(json.dumps([{"number": i["number"], "title": i["title"], "labels": [{"name": l} for l in i["labels"]]}
                      for i in db["issues"].values() if a[0] in i["labels"] and i["state"] == "open"]))
elif cmd == "issue":
    # One issue; labels are turned into {"name": ...} objects, like gh does.
    i = dict(db["issues"][a[0]])
    i["labels"] = [{"name": l} for l in i["labels"]]
    print(json.dumps(i))
elif cmd == "comment":
    # a[0] = issue number, a[1] = file with the comment text.
    db["comments"].append({"issue": a[0], "text": open(a[1]).read()})
    save()
elif cmd == "label":
    # a[0] = issue number, a[1] = add|remove, a[2] = label name. Adding twice or removing a missing label is fine.
    labels = db["issues"][a[0]]["labels"]
    if a[1] == "add" and a[2] not in labels:
        labels.append(a[2])
    if a[1] == "remove" and a[2] in labels:
        labels.remove(a[2])
    save()
elif cmd == "pr-create":
    # a = branch, base, title, body-file. The fake PR is always a draft, and its URL is printed like gh does.
    db["prs"].append({"head": a[0], "base": a[1], "title": a[2], "draft": True})
    save()
    print(f"https://example.test/pr/{len(db['prs'])}")
elif cmd == "pr-feedback":
    # a[0] = PR URL. Already in the normalised shape the real adapter prints.
    print(json.dumps(db.get("pr_feedback", {}).get(a[0], [])))
elif cmd == "issue-comments":
    # a[0] = issue number. Already in the normalised shape the real adapter prints.
    if db.get("issue_comments_fail"):
        print("could not read the issue comments", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(db.get("issue_comments", {}).get(a[0], [])))
elif cmd == "pr-auto-merge":
    # a[0] = PR URL. The test can make this fail, to play "repo does not allow auto-merge".
    if db.get("auto_merge_fail"):
        print("auto-merge is not allowed for this repository", file=sys.stderr)
        sys.exit(1)
    db.setdefault("auto_merge", []).append(a[0])
    # The URL ends in the PR's position (1-based) in db["prs"]; see pr-create above.
    db["prs"][int(a[0].rsplit("/", 1)[1]) - 1]["draft"] = False
    save()
elif cmd in ("pr-comment", "ensure-labels"):
    pass  # nothing to remember; the tests do not look at these
else:
    sys.exit(64)  # unknown subcommand, same code as the real adapter
