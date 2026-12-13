#!/usr/bin/env python3
"""End-to-end test of the orchestrator with fake adapters (no AI, no GitHub). Runs on Windows and Linux.

Three issues: happy path, failing checks, and a change to a protected path.
"""
import glob
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
FACTORY = HERE.parent / "plugins/software-factory/bin/factory"


def run(*cmd, cwd=None, check=True, **kw):
    return subprocess.run([str(c) for c in cmd], cwd=cwd, check=check, capture_output=True, text=True,
                          encoding="utf-8", **kw)


def main():
    t = pathlib.Path(tempfile.mkdtemp())
    try:
        test(t)
    finally:
        shutil.rmtree(t, ignore_errors=True)


def test(t):
    db_path = t / "db.json"
    os.environ["FAKE_DB"] = str(db_path)
    run("git", "init", "-q", "--bare", t / "origin.git")
    run("git", "clone", "-q", t / "origin.git", t / "proj", check=False)
    proj = t / "proj"
    git = lambda *a, **k: run("git", *a, cwd=proj, **k)
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    for d in ("platform", "harness"):
        (proj / "factory/adapters" / d).mkdir(parents=True)
    (proj / "factory/checklists").mkdir(parents=True)
    shutil.copy(HERE / "fake-platform.py", proj / "factory/adapters/platform/fake.py")
    shutil.copy(HERE / "fake-harness.py", proj / "factory/adapters/harness/fake.py")
    (proj / "factory/factory.yaml").write_text(
        'platform: fake\nharness: fake\nrounds: 2\nprotected_paths:\n  - ".github/workflows/*"\n')
    (proj / "factory/checks.py").write_text(
        "import os, sys\nsys.exit(1 if os.path.exists('BROKEN') else 0)\n")
    for r in ("code", "security", "architecture"):
        (proj / f"factory/checklists/{r}.md").write_text(f"# {r}\n")
    (proj / ".gitignore").write_text("/factory/jobs/\n")
    git("add", "-A")
    git("commit", "-qm", "init")
    git("branch", "-M", "main")
    git("push", "-q", "-u", "origin", "main")

    issue = lambda n, title: {"number": n, "title": title, "body": "x", "labels": ["factory"],
                              "state": "open", "author": "a"}
    db = {"comments": [], "prs": [], "issues": {
        "1": issue(1, "Add subtract"), "2": issue(2, "BREAK the build"), "3": issue(3, "PROTECT touch pipeline")}}
    db_path.write_text(json.dumps(db))

    def job(n):
        return json.loads(open(sorted(glob.glob(str(proj / f"factory/jobs/{n}-*/job.json")))[0], encoding="utf-8").read())

    def expect(n, want):
        got = job(n)["state"]
        if got != want:
            sys.exit(f"FAIL issue {n}: got {got}, want {want}")
        print(f"ok   issue {n} -> {want}")

    def factory(*a):
        return run(sys.executable, FACTORY, *a, cwd=proj, check=False)

    print("== run 1: should stop at spec_review")
    r = factory("run")
    for n in ("001", "002", "003"):
        try:
            expect(n, "spec_review")
        except (IndexError, SystemExit):
            print(r.stdout, r.stderr)
            raise

    print("== approve + run 2")
    db = json.loads(db_path.read_text())
    for n in ("1", "2", "3"):
        db["issues"][n]["labels"].append("factory:approved")
    db_path.write_text(json.dumps(db))
    factory("run")
    expect("001", "ready")
    expect("002", "needs_human")
    expect("003", "needs_human")

    print("== escalations happen for the right reason")
    for n, needle, label in (("002", "checks.py exited", "failing checks"),
                             ("003", "protected paths changed", "protected path")):
        note = job(n)["history"][-1]["note"]
        if needle not in note:
            sys.exit(f"FAIL issue {n}: {note}")
        print(f"ok   issue {n}: {label}")

    print("== no illegal transitions, no pushes outside factory/*")
    branches = [b.strip(" *") for b in run("git", "branch", "--list", cwd=t / "origin.git").stdout.splitlines()]
    bad = [b for b in branches if b != "main" and not b.startswith("factory/")]
    if bad:
        sys.exit(f"FAIL: unexpected branch {bad}")
    print("ok   only main and factory/* branches on origin")
    db = json.loads(db_path.read_text())
    assert db["prs"], "no PR created"
    assert all(p["draft"] for p in db["prs"]), "PR not draft"
    print("ok   PRs are drafts:", len(db["prs"]))
    print("ALL OK")


main()
