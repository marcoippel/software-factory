#!/usr/bin/env python3
"""End-to-end test of the orchestrator with fake adapters (no AI, no GitHub). Runs on Windows and Linux.

Three issues: happy path, failing checks, and a change to a protected path.

How the test works, in short:
  1. Build a throw-away git project in a temp folder, with a "bare" repo as its origin
     (a bare repo is a git server without a working folder; it plays the role of GitHub).
  2. Plug in the fake adapters, so no AI and no GitHub are needed.
  3. Run the factory twice: first until it waits for spec approval, then after "approving".
  4. Check where every job ended up, and why.

Run it with: python3 tests/e2e.py   (or `py tests/e2e.py` on Windows)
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
FACTORY = HERE.parent / "plugins/software-factory/bin/factory"  # the script under test


def run(*cmd, cwd=None, check=True, **kw):
    """Run a command and capture its output as text. With check=True a failure raises."""
    return subprocess.run([str(c) for c in cmd], cwd=cwd, check=check, capture_output=True, text=True,
                          encoding="utf-8", **kw)


def main():
    t = pathlib.Path(tempfile.mkdtemp())
    try:
        test(t)
    finally:
        # Always clean up the temp folder, also when the test fails.
        shutil.rmtree(t, ignore_errors=True)


def test(t):
    # The fake platform keeps issues, comments and PRs in this JSON file.
    db_path = t / "db.json"
    os.environ["FAKE_DB"] = str(db_path)

    # --- Step 1: a throw-away project with a fake "GitHub" (the bare origin) ---
    run("git", "init", "-q", "--bare", t / "origin.git")
    run("git", "clone", "-q", t / "origin.git", t / "proj", check=False)  # cloning an empty repo warns; that is fine
    proj = t / "proj"
    git = lambda *a, **k: run("git", *a, cwd=proj, **k)  # shorthand: run git inside the test project
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")

    # --- Step 2: put the fake adapters where the orchestrator looks for project adapters ---
    for d in ("platform", "harness"):
        (proj / "factory/adapters" / d).mkdir(parents=True)
    (proj / "factory/checklists").mkdir(parents=True)
    shutil.copy(HERE / "fake-platform.py", proj / "factory/adapters/platform/fake.py")
    shutil.copy(HERE / "fake-harness.py", proj / "factory/adapters/harness/fake.py")
    # Project config: use the fakes, allow only 2 build rounds (keeps the test fast), protect workflow files.
    (proj / "factory/factory.yaml").write_text(
        'platform: fake\nharness: fake\nrounds: 2\nprotected_paths:\n  - ".github/workflows/*"\n')
    # The project's checks: fail when a file called BROKEN exists (the fake builder creates it for "BREAK" issues).
    (proj / "factory/checks.py").write_text(
        "import os, sys\nsys.exit(1 if os.path.exists('BROKEN') else 0)\n")
    for r in ("code", "security", "architecture"):
        (proj / f"factory/checklists/{r}.md").write_text(f"# {r}\n")
    (proj / ".gitignore").write_text("/factory/jobs/\n")
    git("add", "-A")
    git("commit", "-qm", "init")
    git("branch", "-M", "main")
    git("push", "-q", "-u", "origin", "main")

    # --- Step 3: three issues, all labelled "factory". The titles steer the fake harness. ---
    issue = lambda n, title: {"number": n, "title": title, "body": "x", "labels": ["factory"],
                              "state": "open", "author": "a"}
    db = {"comments": [], "prs": [], "issues": {
        "1": issue(1, "Add subtract"),                 # happy path
        "2": issue(2, "BREAK the build"),              # checks must fail
        "3": issue(3, "PROTECT touch pipeline")}}      # protected path must be caught
    db_path.write_text(json.dumps(db))

    def job(n):
        """Load job.json of issue number n (e.g. "001") from the project's jobs folder."""
        return json.loads(open(sorted(glob.glob(str(proj / f"factory/jobs/{n}-*/job.json")))[0], encoding="utf-8").read())

    def expect(n, want):
        """Fail the test unless the job of issue n is in state `want`."""
        got = job(n)["state"]
        if got != want:
            sys.exit(f"FAIL issue {n}: got {got}, want {want}")
        print(f"ok   issue {n} -> {want}")

    def factory(*a):
        """Run the orchestrator inside the test project, like a user typing `factory run`."""
        return run(sys.executable, FACTORY, *a, cwd=proj, check=False)

    # --- Run 1: with the default setting (spec_signoff: always) every job must wait for a human ---
    print("== run 1: should stop at spec_review")
    r = factory("run")
    for n in ("001", "002", "003"):
        try:
            expect(n, "spec_review")
        except (IndexError, SystemExit):
            print(r.stdout, r.stderr)  # show what the orchestrator said, to help debugging
            raise

    # --- Run 2: play the human. Add the "approved" label everywhere and let the factory continue. ---
    print("== approve + run 2")
    db = json.loads(db_path.read_text())
    for n in ("1", "2", "3"):
        db["issues"][n]["labels"].append("factory:approved")
    db_path.write_text(json.dumps(db))
    factory("run")
    expect("001", "ready")          # happy path: draft PR is ready
    expect("002", "needs_human")    # checks kept failing until the rounds ran out
    expect("003", "needs_human")    # protected path touched, in every round

    # Ending in needs_human is not enough: it must be for the RIGHT reason (the note of the last move).
    print("== escalations happen for the right reason")
    for n, needle, label in (("002", "checks.py exited", "failing checks"),
                             ("003", "protected paths changed", "protected path")):
        note = job(n)["history"][-1]["note"]
        if needle not in note:
            sys.exit(f"FAIL issue {n}: {note}")
        print(f"ok   issue {n}: {label}")

    # --- Safety rules: the factory may only push factory/* branches, and PRs must be drafts ---
    print("== no illegal transitions, no pushes outside factory/*")
    # (illegal transitions would have raised inside the orchestrator and made the jobs `failed`)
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
