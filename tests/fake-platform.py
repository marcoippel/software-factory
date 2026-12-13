#!/usr/bin/env python3
"""Fake platform adapter for tests: a JSON file instead of GitHub."""
import json, os, sys

path = os.environ["FAKE_DB"]
db = json.load(open(path))
cmd, a = sys.argv[1], sys.argv[2:]


def save():
    json.dump(db, open(path, "w"))


if cmd == "issues":
    print(json.dumps([{"number": i["number"], "title": i["title"], "labels": [{"name": l} for l in i["labels"]]}
                      for i in db["issues"].values() if a[0] in i["labels"] and i["state"] == "open"]))
elif cmd == "issue":
    i = dict(db["issues"][a[0]])
    i["labels"] = [{"name": l} for l in i["labels"]]
    print(json.dumps(i))
elif cmd == "comment":
    db["comments"].append({"issue": a[0], "text": open(a[1]).read()}); save()
elif cmd == "label":
    labels = db["issues"][a[0]]["labels"]
    if a[1] == "add" and a[2] not in labels:
        labels.append(a[2])
    if a[1] == "remove" and a[2] in labels:
        labels.remove(a[2])
    save()
elif cmd == "pr-create":
    db["prs"].append({"head": a[0], "base": a[1], "title": a[2], "draft": True}); save()
    print(f"https://example.test/pr/{len(db['prs'])}")
elif cmd in ("pr-comment", "ensure-labels"):
    pass
else:
    sys.exit(64)
