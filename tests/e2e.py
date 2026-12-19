#!/usr/bin/env python3
"""End-to-end test of the orchestrator with fake adapters (no AI, no GitHub). Runs on Windows and Linux.

Three issues: happy path, failing checks, and a change to a protected path.
After they finish, the scorers (judge agents) must have graded each one, without changing its state.
At the end the read-only dashboard (its own program, dashboard.py) is started on a free port
and checked over HTTP. The page's own script is also run against a small fake DOM in Node
(tests/dashboard-render.js) to check what the side panel shows (markdown build report, safe
HTML and links, logs that open, close and switch Preview/Raw); skipped when node is missing.
Notifications go to a fake notify adapter that logs every call and then fails on purpose.
The test checks that "spec_ready" is sent exactly once per spec that waits for sign-off,
never when sign-off is not needed, and that a failing or missing adapter breaks nothing.

How the test works, in short:
  1. Build a throw-away git project in a temp folder, with a "bare" repo as its origin
     (a bare repo is a git server without a working folder; it plays the role of GitHub).
  2. Plug in the fake adapters, so no AI and no GitHub are needed.
  3. Run the factory: first until it waits for spec approval, once more without approving
     (nothing may happen, no notification may be sent twice), then after "approving".
  4. Check where every job ended up, and why.
  5. Then two extra issues (4 and 5) for the notification edge cases. They run after the
     dashboard check, so they do not change the job and PR counts checked before.
  6. Last, the human feedback loop (issue #15): job 001 is sent back from `ready` with a
     PR comment and the label factory:changes-requested; the label is ignored on a
     needs_human job; a label without new comments changes nothing. Then small direct
     checks of move() (the only way out of a finished state), the round budget and the
     webhook's trigger labels.
  7. Then opt-in auto-merge (issue #30): with the default config no PR was handed to
     auto-merge; with `auto_merge: low` a new low-risk job gets it (issue 6); when the
     platform refuses, the job still ends ready and the human is told (issue 7).
     A small table test checks the rule itself, also for medium and high risk
     (the fake intake always says "low", so only the table can reach those).
  8. Then the spec revision loop (issue #32) on a new issue 8: two revision rounds with
     issue comments and the label factory:revise, revise + approved together (revise wins),
     revise without new comments, a failing comment read, and at last approve -> ready.

Run it with: python3 tests/e2e.py   (or `py tests/e2e.py` on Windows)
"""
import glob
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
FACTORY = HERE.parent / "plugins/software-factory/bin/factory"  # the script under test
# The dashboard is a separate program. The orchestrator does not know it, so we start it by its own path.
DASHBOARD = HERE.parent / "plugins/software-factory/dashboard/dashboard.py"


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
    # The fake notify adapter appends one JSON line per notification to this file.
    notify_log = t / "notify.jsonl"
    os.environ["FAKE_NOTIFY_LOG"] = str(notify_log)

    # --- Step 1: a throw-away project with a fake "GitHub" (the bare origin) ---
    run("git", "init", "-q", "--bare", t / "origin.git")
    run("git", "clone", "-q", t / "origin.git", t / "proj", check=False)  # cloning an empty repo warns; that is fine
    proj = t / "proj"
    git = lambda *a, **k: run("git", *a, cwd=proj, **k)  # shorthand: run git inside the test project
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")

    # --- Step 2: put the fake adapters where the orchestrator looks for project adapters ---
    for d in ("platform", "harness", "notify"):
        (proj / "factory/adapters" / d).mkdir(parents=True)
    (proj / "factory/checklists").mkdir(parents=True)
    shutil.copy(HERE / "fake-platform.py", proj / "factory/adapters/platform/fake.py")
    shutil.copy(HERE / "fake-harness.py", proj / "factory/adapters/harness/fake.py")
    shutil.copy(HERE / "fake-notify.py", proj / "factory/adapters/notify/fake.py")
    # Project config: use the fakes, allow only 2 build rounds (keeps the test fast), protect workflow files.
    # `extra` lets the notification checks at the end write a changed config with the same base.
    config = lambda extra="notify: fake\n": (
        'platform: fake\nharness: fake\nrounds: 2\n' + extra + 'protected_paths:\n  - ".github/workflows/*"\n')
    (proj / "factory/factory.yaml").write_text(config())
    # The project's checks: fail when a file called BROKEN exists (the fake builder creates it for "BREAK" issues).
    (proj / "factory/checks.py").write_text(
        "import os, sys\nsys.exit(1 if os.path.exists('BROKEN') else 0)\n")
    for r in ("code", "security", "architecture"):
        (proj / f"factory/checklists/{r}.md").write_text(f"# {r}\n")
    (proj / ".gitignore").write_text("/factory/jobs/\n")
    # Three project scorers next to the plugin's defaults (job-quality, spec-quality):
    #   flaky  - its fake judge answers without a label        -> must count as "unreadable", score 0
    #   off    - samplingRate 0                                -> must never run automatically
    #   broken - labels that can never fail                    -> must show up as an error, not crash
    labels = lambda *scores: "".join(f"  - value: l{i}\n    score: {sc}\n    description: d\n" for i, sc in enumerate(scores))
    for slug, head in (("flaky", "name: Flaky\nlabels:\n" + labels(1.0, 0.0)),
                       ("off", "name: Off\nsamplingRate: 0\nlabels:\n" + labels(1.0, 0.0)),
                       ("broken", "name: Broken\nlabels:\n" + labels(1.0, 0.9))):
        (proj / f"factory/scorers/{slug}").mkdir(parents=True)
        (proj / f"factory/scorers/{slug}/scorer.md").write_text(f"---\n{head}---\nRubric text.\n")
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

    def sent(event):
        """How often `event` was sent, per job id prefix ("001", ...), read from the fake notify log.

        Returns a dict like {"001": 1}. A job that never got the event is not in it.
        No log file yet means nothing was sent at all.
        """
        counts = {}
        if notify_log.exists():
            for line in notify_log.read_text(encoding="utf-8").splitlines():
                rec = json.loads(line)
                if rec["event"] == event:
                    counts[rec["job_id"][:3]] = counts.get(rec["job_id"][:3], 0) + 1
        return counts

    def expect_spec_ready_once(why):
        """Fail unless jobs 001-003 each got exactly one spec_ready. `why` names the moment we check."""
        got = sent("spec_ready")
        if got != {"001": 1, "002": 1, "003": 1}:
            sys.exit(f"FAIL spec_ready {why}: want one per job, got {got}")
        print(f"ok   spec_ready sent exactly once per job {why}")

    # --- Run 1: with the default setting (spec_signoff: always) every job must wait for a human ---
    print("== run 1: should stop at spec_review")
    r = factory("run")
    for n in ("001", "002", "003"):
        try:
            expect(n, "spec_review")
        except (IndexError, SystemExit):
            print(r.stdout, r.stderr)  # show what the orchestrator said, to help debugging
            raise
    # Every waiting spec is announced once. The detail must name the risk, the issue and the label.
    # (The fake adapter exits 1 every time, and the jobs still got here: a failing adapter is harmless.)
    expect_spec_ready_once("after run 1")
    for line in notify_log.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        d = rec["detail"]
        if "risk=low" not in d or f"#{rec['issue']}" not in d or "factory:approved" not in d:
            sys.exit(f"FAIL spec_ready detail: {rec}")
    print("ok   spec_ready detail names the risk, the issue and the approve label")

    # --- Run 1b: nobody approved yet. The jobs keep waiting, and no notification is sent again. ---
    print("== run 1b: still waiting, no duplicate spec_ready")
    factory("run")
    for n in ("001", "002", "003"):
        expect(n, "spec_review")
    expect_spec_ready_once("after a second run without approval")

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
    expect_spec_ready_once("after approval")    # approving must not announce the spec again

    # Ending in needs_human is not enough: it must be for the RIGHT reason (the note of the last move).
    print("== escalations happen for the right reason")
    for n, needle, label in (("002", "checks.py exited", "failing checks"),
                             ("003", "protected paths changed", "protected path")):
        note = job(n)["history"][-1]["note"]
        if needle not in note:
            sys.exit(f"FAIL issue {n}: {note}")
        print(f"ok   issue {n}: {label}")

    # --- Scorers: every finished job is graded, and grading never changes a job's state ---
    print("== scorers")
    scores = lambda n: {r["scorer"]: r for r in job(n)["scores"]}
    for n, want_label, want_score in (("001", "approve", 1.0), ("002", "block", 0.0), ("003", "block", 0.0)):
        got = scores(n)
        for slug in ("job-quality", "spec-quality"):
            r = got[slug]
            if (r["label"], r["score"]) != (want_label, want_score) or r["passed"] != (want_score >= 0.8):
                sys.exit(f"FAIL issue {n} {slug}: {r}")
        if got["flaky"]["label"] != "unreadable" or got["flaky"]["score"] != 0.0 or got["flaky"]["passed"]:
            sys.exit(f"FAIL issue {n}: an unreadable judge answer must score 0, got {got['flaky']}")
        if "off" in got:
            sys.exit(f"FAIL issue {n}: scorer with samplingRate 0 ran automatically")
        if "error" not in got["broken"]:
            sys.exit(f"FAIL issue {n}: an invalid scorer must be reported as an error")
        if not (job(n)["state"] == {"001": "ready"}.get(n, "needs_human")):
            sys.exit(f"FAIL issue {n}: scoring changed the state")
        print(f"ok   issue {n} graded: {want_label}")
    # The grades must also be a comment on the issue (that is where people look, not in server logs).
    db = json.loads(db_path.read_text())
    posted = [c for c in db["comments"] if "Factory scores" in str(c)]
    if len(posted) != 3 or not all("job-quality" in str(c) and "Average" in str(c) for c in posted):
        sys.exit(f"FAIL: expected one score comment per job, got {len(posted)}: {db['comments'][-1:]}")
    print("ok   scores are posted as a comment on each issue")
    out = factory("status").stdout
    if "score=0.67" not in out or "score=0.00" not in out:   # 001: (1+1+0)/3, 002/003: (0+0+0)/3
        sys.exit(f"FAIL: status shows no scores:\n{out}")
    print("ok   factory status shows the scores")
    # `factory score 1` must show the grades, `--run` must replace them (the 'off' scorer runs when asked).
    shown = factory("score", "1").stdout
    if "job-quality: approve" not in shown or "factory/jobs/" not in shown:
        sys.exit(f"FAIL: factory score output:\n{shown}")
    r = factory("score", "1", "--run")
    if r.returncode or "off" not in scores("001"):
        sys.exit(f"FAIL: factory score --run:\n{r.stdout}{r.stderr}")
    print("ok   factory score shows and re-runs the grades")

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

    test_dashboard(proj)
    test_dashboard_render()

    # --- Notification edge cases. They come last because they add issues 4 and 5. ---
    # The dashboard test left a broken job.json behind on purpose. `factory run` reads all
    # jobs and would trip over it, so we remove it first.
    shutil.rmtree(proj / "factory/jobs/099-broken")

    def set_config(extra):
        """Write factory.yaml with `extra` lines, and commit + push it, like a real project change."""
        (proj / "factory/factory.yaml").write_text(config(extra))
        git("commit", "-qam", "config")
        git("push", "-q", "origin", "main")

    def add_issue(n, title):
        """Add an open issue with the trigger label to the fake platform."""
        db = json.loads(db_path.read_text())
        db["issues"][str(n)] = issue(n, title)
        db_path.write_text(json.dumps(db))

    # No sign-off needed: only high-risk jobs need it, and the fake intake always says "low".
    print("== no sign-off needed: no spec_ready")
    set_config("notify: fake\ngates:\n  spec_signoff: high_risk\n")
    add_issue(4, "Add multiply")
    factory("run")
    expect("004", "ready")    # went past spec_review without a human
    if "004" in sent("spec_ready"):
        sys.exit("FAIL: spec_ready was sent although no sign-off was needed")
    print("ok   no spec_ready when sign-off is not required")

    # A notify adapter that does not exist must be skipped, not park the job as failed.
    print("== missing notify adapter")
    set_config("notify: no-such-adapter\ngates:\n  spec_signoff: always\n")
    add_issue(5, "Add divide")
    factory("run")
    expect("005", "spec_review")    # not "failed"
    if "005" in sent("spec_ready"):
        sys.exit("FAIL: the missing adapter cannot have logged anything")
    print("ok   a missing notify adapter breaks nothing")

    test_human_feedback(proj, db_path, factory, job, expect)

    # --- Auto-merge (issue #30). Last, so the PR and job counts checked above stay valid. ---
    # Until now the config never mentioned auto_merge, so the default ("never") applied.
    # Jobs 001 and 004 became ready that way: neither may have been handed to auto-merge.
    print("== auto-merge: off by default")
    db = json.loads(db_path.read_text())
    if db.get("auto_merge") or any("Auto-merge" in c["text"] for c in db["comments"]):
        sys.exit(f"FAIL: auto-merge was used without opting in: {db.get('auto_merge')}")
    print("ok   the default config never asks for auto-merge")

    # Opt in. spec_signoff: high_risk, so the low-risk job runs to the end without a human.
    print("== auto-merge: low-risk job with auto_merge: low")
    set_config("auto_merge: low\ngates:\n  spec_signoff: high_risk\n")
    add_issue(6, "Add power")
    factory("run")
    expect("006", "ready")
    pr6 = job("006")["pr"]
    db = json.loads(db_path.read_text())
    pr = db["prs"][int(pr6.rsplit("/", 1)[1]) - 1]
    if pr6 not in db.get("auto_merge", []) or pr["draft"]:
        sys.exit(f"FAIL: PR of 006 not handed to auto-merge: {db.get('auto_merge')} {pr}")
    if not any(c["issue"] == "6" and "Auto-merge is on" in c["text"] for c in db["comments"]):
        sys.exit("FAIL: the issue comment does not say auto-merge is on")
    print("ok   auto-merge turned on for the low-risk job, and the issue says so")

    # The platform refuses (like a repo with "Allow auto-merge" switched off).
    print("== auto-merge: the platform refuses")
    db = json.loads(db_path.read_text())
    db["auto_merge_fail"] = True
    db_path.write_text(json.dumps(db))
    add_issue(7, "Add modulo")
    factory("run")
    expect("007", "ready")    # not "failed": a refused auto-merge must not break a job
    db = json.loads(db_path.read_text())
    if job("007")["pr"] in db.get("auto_merge", []):
        sys.exit("FAIL: a refused auto-merge was recorded as done")
    if "factory:ready-for-review" not in db["issues"]["7"]["labels"]:
        sys.exit(f"FAIL: ready label missing on 007: {db['issues']['7']['labels']}")
    if not any(c["issue"] == "7" and "could not be turned on" in c["text"] and "merge by hand" in c["text"]
               for c in db["comments"]):
        sys.exit("FAIL: the issue comment does not ask the human to merge by hand")
    print("ok   a refused auto-merge leaves the job ready and asks the human to merge")

    test_spec_revision(proj, db_path, factory, job, expect, set_config, add_issue, sent)

    test_auto_merge_rule()
    test_move_edges()
    test_rounds_left()
    test_webhook_labels()
    test_telegram_format()
    print("ALL OK")


def load_orchestrator():
    """Load bin/factory as a module, so a test can call its functions directly.

    Loading only defines things: main() runs only when the file is started as a script.
    bin/factory has no .py suffix, so we need SourceFileLoader to load it by path.
    """
    import importlib.machinery, importlib.util
    loader = importlib.machinery.SourceFileLoader("factory_under_test", str(FACTORY))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def test_human_feedback(proj, db_path, factory, job, expect):
    """A human sends the ready job 001 back to build with PR feedback (issue #15).

    Done after the notification cases, so the job and PR counts checked earlier stay valid.
    Checks, in order:
      1. The full loop: label + new PR comment -> ready -> build -> ... -> ready again.
         The builder prompt has the new comment and the untrusted-data warning, and not
         the old comment or the factory's own PR summary. The label is removed, the same PR
         is used, the round budget is reset and the scores are new.
      2. The label on a needs_human job (002) changes nothing.
      3. The label again on 001, without new comments: it stays ready, gets a comment,
         and the label is removed.
    """
    import datetime as dt
    import time
    print("== human feedback: a ready job goes back to build")
    LABEL = "factory:changes-requested"
    j1 = job("001")
    ready_at = dt.datetime.fromisoformat([h["at"] for h in j1["history"] if h["to"] == "ready"][-1])
    # Times relative to the moment 001 became ready. GitHub-style "Z" times, to test that parsing.
    at = lambda minutes: (ready_at + dt.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db = json.loads(db_path.read_text())
    db["pr_feedback"] = {j1["pr"]: [
        {"author": "h", "created_at": at(-5), "kind": "comment", "body": "OLD COMMENT before ready"},
        {"author": "h", "created_at": at(1), "kind": "comment", "body": "Factory result: all gates passed"},
        {"author": "h", "created_at": at(1), "kind": "review", "body": "   "},   # empty approval: skipped
        {"author": "h", "created_at": at(1), "kind": "comment", "body": "PLEASE MOVE the web server out"},
        # Tildes in the text must not close the fence around the feedback.
        {"author": "h", "created_at": at(2), "kind": "review-comment", "path": "calc.py",
         "body": "INLINE NOTE ~~~~~~ here"},
    ]}
    db["issues"]["1"]["labels"].append(LABEL)
    db_path.write_text(json.dumps(db))
    prs_before = len(db["prs"])
    scores_before = {r["scorer"]: r["at"] for r in j1["scores"]}
    time.sleep(1.1)   # score times have whole seconds: make sure the new ones are later
    r = factory("run")
    expect("001", "ready")
    j1b = job("001")
    if not any(h["from"] == "ready" and h["to"] == "build" and h["note"] == "changes requested by a human"
               for h in j1b["history"]):
        sys.exit(f"FAIL: no ready -> build entry in the history:\n{r.stdout}{r.stderr}")
    if j1b["history"][-1]["to"] != "ready":
        sys.exit(f"FAIL: 001 did not end with a move to ready: {j1b['history'][-1]}")
    print("ok   001 went ready -> build through move() and ended in ready again")
    jd = proj / "factory/jobs" / j1b["id"]
    prompt = (jd / f"prompts/builder-round{j1b['round']}.md").read_text(encoding="utf-8")
    for want in ("PLEASE MOVE the web server out", "INLINE NOTE ~~~~~~ here", "calc.py", "UNTRUSTED DATA",
                 "## Human feedback on the pull request", "~~~~~~~text", "human-feedback-1.md"):
        if want not in prompt:
            sys.exit(f"FAIL: builder prompt misses {want!r}")
    for unwanted in ("OLD COMMENT", "Factory result: all gates passed"):
        if unwanted in prompt.split("## Human feedback on the pull request", 1)[1]:
            sys.exit(f"FAIL: builder prompt has filtered feedback {unwanted!r}")
    print("ok   the builder prompt has the new feedback, fenced and marked untrusted, and nothing old")
    db = json.loads(db_path.read_text())
    labels = db["issues"]["1"]["labels"]
    if LABEL in labels or "factory:ready-for-review" not in labels:
        sys.exit(f"FAIL: labels after the loop: {labels}")
    if len(db["prs"]) != prs_before:
        sys.exit(f"FAIL: a new PR was opened ({prs_before} -> {len(db['prs'])})")
    print("ok   label removed, ready label back, same PR")
    # Budget: the human round starts counting at the round the job had (1), so with
    # rounds: 2 it could still have one more retry. The round number itself keeps counting.
    if j1b.get("round_base") != j1["round"] or j1b["round"] != j1["round"] + 1:
        sys.exit(f"FAIL: round {j1b['round']} / round_base {j1b.get('round_base')} (was round {j1['round']})")
    print("ok   round number keeps counting, round budget starts again")
    new_scores = {r["scorer"]: r["at"] for r in j1b["scores"]}
    if not new_scores or any(new_scores[k] <= scores_before.get(k, "") for k in new_scores):
        sys.exit(f"FAIL: scores were not re-run: {scores_before} -> {new_scores}")
    print("ok   the scorers graded the job again")

    # The label on a job that is not ready (002 is needs_human) is ignored completely.
    print("== human feedback: ignored on needs_human, nothing new on ready")
    j2 = job("002")
    db = json.loads(db_path.read_text())
    db["issues"]["2"]["labels"].append(LABEL)
    db_path.write_text(json.dumps(db))
    factory("run")
    if job("002") != j2:
        sys.exit("FAIL: the label changed a needs_human job")
    if LABEL not in json.loads(db_path.read_text())["issues"]["2"]["labels"]:
        sys.exit("FAIL: the label was removed from a needs_human job")
    print("ok   the label on a needs_human job changes nothing")

    # The label again on 001, but all PR comments are older than its new `ready`.
    before = job("001")
    db = json.loads(db_path.read_text())
    n_comments = len(db["comments"])
    # The fake comments above were dated a minute after the FIRST ready, which may still be
    # later than the new ready (the test runs fast). Date them all at that first ready time,
    # so every comment is older than the new ready and must be ignored.
    for c in db["pr_feedback"][before["pr"]]:
        c["created_at"] = at(0)
    db["issues"]["1"]["labels"].append(LABEL)
    db_path.write_text(json.dumps(db))
    factory("run")
    after = job("001")
    db = json.loads(db_path.read_text())
    if after["state"] != "ready" or after["history"] != before["history"]:
        sys.exit(f"FAIL: 001 moved without new feedback: {after['history'][-1]}")
    if LABEL in db["issues"]["1"]["labels"]:
        sys.exit("FAIL: the label stayed on 001 although there was no new feedback")
    if not any("No new feedback" in c["text"] for c in db["comments"][n_comments:]):
        sys.exit("FAIL: no comment that explains why nothing happened")
    print("ok   no new feedback: 001 stays ready, gets a comment and loses the label")


def test_spec_revision(proj, db_path, factory, job, expect, set_config, add_issue, sent):
    """A human has the spec of a new issue 8 rewritten, twice, before approving it (issue #32).

    Runs last among the full runs, on its own issue, so the counts checked earlier stay valid.
    Checks, in order:
      1. Round 1: one new issue comment + factory:revise -> the job goes spec_review -> spec
         -> spec_review. spec_round is 1, a second spec comment is posted (marked as a
         revision, with the revise label in its footer), factory:revise is gone and
         factory:spec-review stays. The previous spec, the feedback file (fenced, untrusted)
         and the archived first prompt exist, and the new prompt names both files.
         The revised spec is announced again (spec_ready).
      2. Round 2 with revise AND approved: revise wins, approved is removed, no build starts.
         Only the comment made after the last spec post is used; older comments and the
         factory's own "no new comments" note are not.
      3. revise without new comments: no agent run, a note on the issue, label removed.
      4. The comments cannot be read: nothing changes and the label stays.
      5. approved: the job builds and ends ready. `factory status` shows spec=2.
    """
    import datetime as dt
    print("== spec revision: comments + factory:revise rewrite the spec")
    REVISE = "factory:revise"
    set_config("notify: fake\ngates:\n  spec_signoff: always\n")
    add_issue(8, "Add square root")
    factory("run")
    expect("008", "spec_review")
    jd = next((proj / "factory/jobs").glob("008-*"))
    stamp = lambda j, minutes=0: (dt.datetime.fromisoformat(
        [h["at"] for h in j["history"] if h["to"] == "spec_review"][-1]) + dt.timedelta(minutes=minutes)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")   # GitHub-style "Z" time, relative to the last spec post

    def human(comments, *labels):
        """Play the human: set the issue comments (replacing the old list) and add labels."""
        db = json.loads(db_path.read_text())
        db.setdefault("issue_comments", {})["8"] = comments
        db["issues"]["8"]["labels"] += [l for l in labels if l not in db["issues"]["8"]["labels"]]
        db_path.write_text(json.dumps(db))

    def spec_posts():
        """The spec comments the factory posted on issue 8, oldest first."""
        return [c["text"] for c in json.loads(db_path.read_text())["comments"]
                if c["issue"] == "8" and "To approve this spec" in c["text"]]

    labels8 = lambda: json.loads(db_path.read_text())["issues"]["8"]["labels"]

    # --- Round 1 ---
    j0 = job("008")
    human([{"author": "h", "created_at": stamp(j0, -5), "kind": "comment", "body": "BEFORE THE SPEC"},
           {"author": "h", "created_at": stamp(j0, 1), "kind": "comment",
            "body": "ROUND ONE: please add an error case ~~~~~~ here"}], REVISE)
    r = factory("run")
    expect("008", "spec_review")
    j1 = job("008")
    if j1.get("spec_round") != 1 or not any(h["from"] == "spec_review" and h["to"] == "spec"
                                            for h in j1["history"]):
        sys.exit(f"FAIL: round 1 did not go spec_review -> spec:\n{r.stdout}{r.stderr}")
    posts = spec_posts()
    if len(posts) != 2 or not posts[1].startswith("Revised spec (revision 1)") or REVISE not in posts[1]:
        sys.exit(f"FAIL: expected a second, revised spec comment naming {REVISE}: {posts}")
    if REVISE in labels8() or "factory:spec-review" not in labels8():
        sys.exit(f"FAIL: labels after round 1: {labels8()}")
    fb = (jd / "spec-feedback-1.md").read_text(encoding="utf-8")
    # The comment has a run of 6 tildes, so the fence must be 7 long: the comment cannot close it.
    if "UNTRUSTED DATA" not in fb or not fb.rstrip().endswith("~~~~~~~") \
            or "~~~~~~~text\n--- comment by h" not in fb or "ROUND ONE" not in fb or "BEFORE THE SPEC" in fb:
        sys.exit(f"FAIL: spec-feedback-1.md:\n{fb}")
    prompt = (jd / "prompts/spec-writer-round0.md").read_text(encoding="utf-8")
    for want in ("spec-v1.md", "spec-feedback-1.md", "Spec revision: 1", "UNTRUSTED DATA"):
        if want not in prompt:
            sys.exit(f"FAIL: spec-writer prompt misses {want!r}")
    for f in ("spec-v1.md", "prompts/spec-writer-v1-round0.md", "logs/spec-writer-v1-round0.log"):
        if not (jd / f).exists():
            sys.exit(f"FAIL: {f} was not kept")
    if sent("spec_ready").get("008") != 2:
        sys.exit(f"FAIL: the revised spec was not announced again: {sent('spec_ready')}")
    print("ok   round 1: spec rewritten with the new comment, posted again, label removed")

    # --- Round 2: revise and approved together. Only the newest comment counts. ---
    human([{"author": "h", "created_at": stamp(j1, -5), "kind": "comment", "body": "ROUND ONE again"},
           {"author": "h", "created_at": stamp(j1, 0), "kind": "comment", "body": "SAME SECOND as the post"},
           {"author": "h", "created_at": stamp(j1, 1), "kind": "comment",
            "body": "Factory note: no new comments on the spec. old note"},
           {"author": "h", "created_at": stamp(j1, 2), "kind": "comment", "body": "ROUND TWO: rename it"}],
          REVISE, "factory:approved")
    factory("run")
    expect("008", "spec_review")
    j2 = job("008")
    if j2.get("spec_round") != 2 or any(h["to"] == "build" for h in j2["history"]):
        sys.exit(f"FAIL: round 2: spec_round {j2.get('spec_round')}, history {j2['history']}")
    if "factory:approved" in labels8() or REVISE in labels8():
        sys.exit(f"FAIL: revise must win and remove approved: {labels8()}")
    fb = (jd / "spec-feedback-2.md").read_text(encoding="utf-8")
    if "ROUND TWO" not in fb or any(x in fb for x in ("ROUND ONE", "SAME SECOND", "old note")):
        sys.exit(f"FAIL: spec-feedback-2.md has the wrong comments:\n{fb}")
    if len(spec_posts()) != 3 or not (jd / "spec-v2.md").exists():
        sys.exit("FAIL: round 2 did not post a third spec or keep spec-v2.md")
    print("ok   round 2: revise wins over approved, only the newest comment is used")

    # --- revise without new comments: nothing is rewritten ---
    human([{"author": "h", "created_at": stamp(j2, 0), "kind": "comment", "body": "ROUND TWO: rename it"}],
          REVISE)
    db = json.loads(db_path.read_text())
    n_comments = len(db["comments"])
    logs_before = sorted(p.name for p in (jd / "logs").iterdir())
    factory("run")
    j3 = job("008")
    db = json.loads(db_path.read_text())
    if j3["history"] != j2["history"] or j3["spec_round"] != 2 or REVISE in labels8():
        sys.exit(f"FAIL: revise without new comments changed the job or kept the label: {labels8()}")
    if sorted(p.name for p in (jd / "logs").iterdir()) != logs_before:
        sys.exit("FAIL: an agent ran although there was no new comment")
    new = [c["text"] for c in db["comments"][n_comments:]]
    if len(new) != 1 or not new[0].startswith("Factory note: no new comments on the spec."):
        sys.exit(f"FAIL: expected one 'no new comments' note: {new}")
    print("ok   revise without new comments: no agent run, a note, label removed")

    # --- the comments cannot be read: the job waits and the label stays ---
    human([{"author": "h", "created_at": stamp(j2, 3), "kind": "comment", "body": "never read"}], REVISE)
    db = json.loads(db_path.read_text())
    db["issue_comments_fail"] = True
    db_path.write_text(json.dumps(db))
    r = factory("run")
    if job("008") != j3 or REVISE not in labels8() or "could not read the issue comments" not in r.stderr:
        sys.exit(f"FAIL: a failing comment read changed something:\n{r.stderr}")
    db = json.loads(db_path.read_text())
    db["issue_comments_fail"] = False
    db["issues"]["8"]["labels"].remove(REVISE)
    db_path.write_text(json.dumps(db))
    print("ok   a failing comment read keeps the job waiting and the label in place")

    # --- approve: the last spec is built ---
    human([], "factory:approved")
    factory("run")
    expect("008", "ready")
    status = factory("status").stdout
    if not any(l.startswith(j3["id"]) and "spec=2" in l for l in status.splitlines()):
        sys.exit(f"FAIL: factory status does not show spec=2:\n{status}")
    print("ok   approved after two revisions: the job builds, status shows spec=2")


def test_auto_merge_rule():
    """wants_auto_merge() says yes only for `auto_merge: low` + `risk: low` + a PR (issue #30).

    A table of (config value, risk, pr) -> expected answer. MISSING means "key not there at all".
    It checks the fail-closed side most: odd values, other risks or no PR must all say no.
    """
    print("== auto-merge rule")
    orch = load_orchestrator()
    MISSING = object()   # a marker: leave the key out of the dict
    pr = "https://example.test/pr/1"
    table = [
        ("low", "low", pr, True),
        ("never", "low", pr, False),
        (MISSING, "low", pr, False),      # no setting = the default "never"
        ("LOW", "low", pr, False),        # exact match only, no case folding
        (True, "low", pr, False),         # YAML `auto_merge: yes` becomes True; not "low"
        ("low", "medium", pr, False),
        ("low", "high", pr, False),
        ("low", None, pr, False),
        ("low", MISSING, pr, False),
        ("low", "low", None, False),      # no PR, nothing to merge
        ("low", "low", MISSING, False),
    ]
    for setting, risk, url, want in table:
        cfg = {} if setting is MISSING else {"auto_merge": setting}
        job = {k: v for k, v in (("risk", risk), ("pr", url)) if v is not MISSING}
        got = orch.wants_auto_merge(cfg, job)
        if got is not want:
            sys.exit(f"FAIL wants_auto_merge({cfg}, {job}) = {got!r}, want {want}")
    print(f"ok   the auto-merge rule holds for {len(table)} cases")


def test_move_edges():
    """move() may leave a terminal state only by ready -> build (issue #15). Everything else must raise."""
    print("== move(): the only way out of a terminal state is ready -> build")
    orch = load_orchestrator()
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        # move() only uses ctx.jobs (to save job.json), so a tiny stand-in is enough.
        ctx = type("Ctx", (), {"jobs": tmp})()
        (tmp / "x").mkdir()
        allowed = []
        for frm in sorted(orch.TERMINAL):
            for to in orch.TRANSITIONS:
                jb = {"id": "x", "state": frm, "history": []}
                try:
                    orch.move(ctx, jb, to, "test")
                    allowed.append((frm, to))
                except RuntimeError:
                    if jb["state"] != frm or jb["history"]:
                        sys.exit(f"FAIL: a refused move {frm} -> {to} still changed the job")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if allowed != [("ready", "build")]:
        sys.exit(f"FAIL: allowed edges out of terminal states: {allowed}")
    print("ok   only ready -> build is allowed; every other edge out of ready/needs_human/rejected/failed raises")
    # Issue #32: a spec waiting for approval may go back to the spec-writer.
    if "spec" not in orch.TRANSITIONS["spec_review"]:
        sys.exit("FAIL: spec_review -> spec is not allowed")
    print("ok   spec_review -> spec is allowed (spec revision)")


def test_rounds_left():
    """The round budget counts from round_base, so a human loop gets a fresh budget (issue #15)."""
    print("== round budget after a human reopen")
    orch = load_orchestrator()
    ctx = type("Ctx", (), {"cfg": {"rounds": 2}})()
    for jb, want in (({"round": 1}, True), ({"round": 2}, False),                  # old jobs: as before
                     ({"round": 2, "round_base": 2}, True), ({"round": 3, "round_base": 2}, True),
                     ({"round": 4, "round_base": 2}, False)):
        if orch.rounds_left(ctx, jb) != want:
            sys.exit(f"FAIL: rounds_left({jb}) should be {want}")
    print("ok   a reopened job at the old round limit still gets new rounds")


def test_webhook_labels():
    """The webhook receiver must start a run for the human labels (issues #15 and #32)."""
    print("== webhook trigger labels")
    import importlib.util
    spec = importlib.util.spec_from_file_location("webhook_under_test", HERE.parent / "webhook_receiver.py")
    wh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wh)   # only defines things; the server starts only as a script
    want = {"factory", "factory:approved", "factory:answered", "factory:changes-requested", "factory:revise"}
    if not want <= wh.TRIGGER_LABELS:
        sys.exit(f"FAIL: TRIGGER_LABELS = {wh.TRIGGER_LABELS}")
    print("ok   factory:changes-requested and factory:revise start a run")


def test_telegram_format():
    """Check how the Telegram adapter formats messages, without sending anything.

    We load telegram.py as a module. Its main() only runs when it is started as a
    script, so loading it does not send a message or exit.
    Checks: spec_ready has its own emoji and headline; `ready` looks as before;
    an unknown event falls back to the info emoji with the event name as headline.
    """
    print("== telegram message format")
    import importlib.util
    path = HERE.parent / "plugins/software-factory/adapters/notify/telegram.py"
    spec = importlib.util.spec_from_file_location("telegram_under_test", path)
    tg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tg)
    msg = lambda event: tg.build_message(event, "012-x", "12", "T", "-", "d").splitlines()[0]
    for event, want in (("spec_ready", "📝 <b>Spec waiting for approval</b>"),
                        ("ready", "✅ <b>PR ready for review</b>"),
                        ("needs_human", "⚠️ <b>Needs human help</b>"),
                        ("failed", "❌ <b>Job failed</b>"),
                        ("something_new", "ℹ️ <b>something_new</b>")):
        if msg(event) != want:
            sys.exit(f"FAIL telegram {event}: {msg(event)!r}, want {want!r}")
    full = tg.build_message("ready", "012-x", "12", "T", "https://pr", "d")
    if full != '✅ <b>PR ready for review</b>\nIssue #12 · T\nd\nPR: <a href="https://pr">https://pr</a>\nJob: <code>012-x</code>':
        sys.exit(f"FAIL telegram ready message changed: {full!r}")
    print("ok   telegram formats spec_ready, the old events and unknown events")


def test_dashboard_render():
    """Run the dashboard page's script in Node against a fake DOM and check the side panel.

    Why: the HTTP checks only see the HTML file, not what its JavaScript draws.
    Issue #20 was such a drawing bug: Rounds and Logs showed "[object HTMLDivElement]".
    tests/dashboard-render.js renders one job WITH a round and two logs and one job WITHOUT,
    clicks through the logs (open, second log, Preview/Raw, redraw, close) and prints JSON.
    Here we check that JSON. Issue #26 checks: the build report is rendered as markdown,
    HTML in reports and logs stays text, only http(s) links become links, the log button
    toggles, and Preview/Raw works and survives a redraw. Issue #28 checks: the Scores
    section has one row per scorer with its label, a score opens (in Preview, as markdown),
    switches to Raw and closes, HTML in a score stays text, and an empty job says "no scores yet".
    Without `node` on PATH (e.g. a Windows dev box) we print "skip" and return.
    The gate container has node, so the gate always runs this check.
    """
    print("== dashboard render (node)")
    node = shutil.which("node")
    if not node:
        print("skip dashboard render check: node not found")
        return
    page = HERE.parent / "plugins/software-factory/dashboard/dashboard.html"
    proc = run(node, HERE / "dashboard-render.js", page, check=False)
    if proc.returncode != 0:
        sys.exit(f"FAIL: dashboard-render.js exit {proc.returncode}\n{proc.stderr[-1500:]}")
    r = json.loads(proc.stdout)
    w, after, wo = r["with"], r["withAfterClick"], r["without"]

    # The bug itself: an array turned into text. Must never show up again.
    for name, snap in (("with", w), ("after click", after), ("without", wo)):
        if "[object " in snap["text"]:
            sys.exit(f"FAIL: panel ({name}) shows '[object ...]': {snap['text']!r}")
    print("ok   no '[object ...]' text in the side panel")

    # Rounds: per round the gate, the reviews and the build report.
    for want in ("Round 1", "Gate: PASS", "Reviews: code PASS", "Built it."):
        if want not in w["text"]:
            sys.exit(f"FAIL: rounds section misses {want!r}: {w['text']!r}")
    if w["rounds"] != 1:
        sys.exit(f"FAIL: expected 1 round box, got {w['rounds']}")
    print("ok   rounds show gate, reviews and build report")

    # Logs: one "show log ..." button per log, and clicking it opens the log.
    # The clicked button now says "hide log ..." (it toggles, issue #26).
    if w["logButtons"] != ["show log builder-round1.log", "show log report.md.log"]:
        sys.exit(f"FAIL: log buttons: {w['logButtons']!r}")
    if r["clickFetched"] != ["/api/jobs/001-with/logs/builder-round1.log"]:
        sys.exit(f"FAIL: clicking the log button fetched {r['clickFetched']!r}")
    if r["logText"] not in after["pres"] or \
            after["logButtons"] != ["hide log builder-round1.log", "show log report.md.log"]:
        sys.exit(f"FAIL: opened log not shown after a redraw: {after!r}")
    print("ok   a 'show log' button per log, and a click opens the log")

    # AC1: the build report is rendered as markdown: real headings, bold, lists and code,
    # and none of the raw markers (#, **, backticks) are left in its visible text.
    rt, tags = w["roundText"] or "", w["roundTags"]
    for want in ("H4", "H5", "STRONG", "OL", "UL", "LI", "CODE", "PRE"):
        if want not in tags:
            sys.exit(f"FAIL: build report misses a <{want.lower()}>: {tags!r}")
    for raw in ("#", "**", "`"):
        if raw in rt:
            sys.exit(f"FAIL: build report still shows raw {raw!r}: {rt!r}")
    for want in ("Build report", "What I did", "bold words", "code span", "first step", "bullet two"):
        if want not in rt:
            sys.exit(f"FAIL: build report misses the text {want!r}: {rt!r}")
    print("ok   build report rendered as markdown (headings, bold, lists, code)")

    # AC2: HTML in the report and in a log (Preview and Raw) is shown as literal text.
    # No <script> or <img> element may exist, and no "on..." attribute anywhere.
    steps = {"with": w, "after click": after, "md preview": r["mdOpen"], "md raw": r["mdRaw"],
             "md raw redraw": r["mdRawRedraw"], "md preview again": r["mdPreview"],
             "closed": r["closed"], "closed redraw": r["closedRedraw"]}
    for name, snap in steps.items():
        bad = [t for t in snap["tags"] if t in ("SCRIPT", "IMG", "IFRAME", "STYLE")]
        if bad or snap["onAttrs"]:
            sys.exit(f"FAIL: panel ({name}) has HTML from the input: tags {bad!r}, on-attrs {snap['onAttrs']!r}")
    for want in ("<script>alert(1)</script>", "<img src=x onerror=alert(1)>"):
        if want not in rt:
            sys.exit(f"FAIL: build report does not show {want!r} as text: {rt!r}")
        if want not in r["mdOpen"]["text"]:
            sys.exit(f"FAIL: log preview does not show {want!r} as text")
    if r["mdLog"] not in r["mdRaw"]["pres"]:
        sys.exit(f"FAIL: raw view of the markdown log is not its exact text: {r['mdRaw']['pres']!r}")
    print("ok   HTML in a build report or log is shown as text, never as elements")

    # AC3: only http(s) links become <a>, with rel=noopener noreferrer and a new tab.
    # javascript: and data: links stay text (the whole "[text](url)" is visible).
    def links(snap):
        '''The links in one snapshot, without the PR link (that one has its own check).'''
        return [a for a in snap["anchors"] if a["text"] != "PR"]
    want_report = [{"href": "https://example.invalid/ok", "rel": "noopener noreferrer", "target": "_blank", "text": "ok"}]
    if links(w) != want_report:
        sys.exit(f"FAIL: build report links: {links(w)!r}")
    want_log = want_report + [{"href": "https://example.invalid/log", "rel": "noopener noreferrer",
                               "target": "_blank", "text": "good"}]
    if links(r["mdOpen"]) != want_log:
        sys.exit(f"FAIL: log preview links: {links(r['mdOpen'])!r}")
    for name, snap in steps.items():
        if any(not a["href"].startswith(("http://", "https://")) for a in snap["anchors"]):
            sys.exit(f"FAIL: panel ({name}) has a non-http(s) link: {snap['anchors']!r}")
    if "[bad](javascript:alert(1))" not in rt or "[bad2](data:text/html,x)" not in rt:
        sys.exit(f"FAIL: refused links are not shown as plain text: {rt!r}")
    print("ok   only http(s) links are clickable, with rel=noopener noreferrer")

    # AC6: a plain log opens in Raw, a markdown log opens in Preview.
    # `views` lists, per open log (top to bottom), its pressed button.
    if after["views"] != ["Raw"] or r["mdOpen"]["views"] != ["Raw", "Preview"]:
        sys.exit(f"FAIL: first view: plain log {after['views']!r}, both logs {r['mdOpen']['views']!r}")
    if r["mdOpen"]["mdCount"] != 2:   # the build report + the log preview
        sys.exit(f"FAIL: markdown log preview not rendered: {r['mdOpen']!r}")
    print("ok   a plain log opens as Raw, a markdown log as Preview")

    # AC5: Preview/Raw switches the view; Raw is the exact text; the choice survives a redraw.
    for name in ("mdRaw", "mdRawRedraw"):
        snap = r[name]
        if snap["views"] != ["Raw", "Raw"] or r["mdLog"] not in snap["pres"] or snap["mdCount"] != 1:
            sys.exit(f"FAIL: Raw view ({name}): {snap!r}")
    if r["mdPreview"]["views"] != ["Raw", "Preview"] or r["mdPreview"]["mdCount"] != 2:
        sys.exit(f"FAIL: back to Preview: {r['mdPreview']!r}")
    print("ok   Preview/Raw switches the view and keeps the choice after a redraw")

    # AC4: the same button closes the log again; it stays closed after a redraw.
    for name in ("closed", "closedRedraw"):
        snap = r[name]
        if snap["logButtons"] != ["show log builder-round1.log", "hide log report.md.log"] \
                or r["logText"] in snap["pres"] or snap["views"] != ["Preview"]:
            sys.exit(f"FAIL: closing a log ({name}): {snap!r}")
    print("ok   a log opens and closes with the same button, also after a redraw")

    # Issue #28, AC1: a Scores section with one button per scorer and its label next to it.
    # A score without a label shows "—". The section sits between Rounds and Logs.
    if w["scoreButtons"] != ["show score job-quality", "show score spec-quality"] \
            or w["scoreLabels"] != ["approve", "—"]:
        sys.exit(f"FAIL: score rows: {w['scoreButtons']!r} {w['scoreLabels']!r}")
    t = w["text"]
    if not (t.index("Rounds") < t.index("Scores") < t.index("show score job-quality") < t.index("Logs")):
        sys.exit(f"FAIL: Scores section is not between Rounds and Logs: {t!r}")
    print("ok   the Scores section lists each scorer with its label")

    # Issue #28, AC2: a score opens with its button, fetches the score URL, starts in
    # Preview (rendered markdown), switches to Raw (the exact text) and closes again.
    so, sr, sc = r["scoreOpen"], r["scoreRaw"], r["scoreClosed"]
    if r["scoreFetched"] != ["/api/jobs/001-with/scores/job-quality.md"]:
        sys.exit(f"FAIL: clicking the score button fetched {r['scoreFetched']!r}")
    if so["scoreButtons"] != ["hide score job-quality", "show score spec-quality"] \
            or so["views"] != ["Preview", "Preview"] or "H5" not in so["scoreTags"] or "STRONG" not in so["scoreTags"]:
        sys.exit(f"FAIL: opened score is not shown as markdown in Preview: {so!r}")
    if sr["views"] != ["Raw", "Preview"] or r["scoreMd"] not in sr["pres"]:
        sys.exit(f"FAIL: score Raw view: {sr!r}")
    if sc["scoreButtons"] != ["show score job-quality", "show score spec-quality"] \
            or sc["views"] != ["Preview"] or r["scoreMd"] in sc["pres"]:
        sys.exit(f"FAIL: closing a score: {sc!r}")
    print("ok   a score opens in Preview as markdown, switches to Raw and closes")

    # Issue #28, safety: HTML in a score stays text, in Preview and Raw.
    for name, snap in (("score preview", so), ("score raw", sr), ("score closed", sc)):
        bad = [t for t in snap["tags"] if t in ("SCRIPT", "IMG", "IFRAME", "STYLE")]
        if bad or snap["onAttrs"]:
            sys.exit(f"FAIL: panel ({name}) has HTML from the input: tags {bad!r}, on-attrs {snap['onAttrs']!r}")
    for want in ("<script>alert(1)</script>", "<img src=x onerror=alert(1)>"):
        if want not in so["text"]:
            sys.exit(f"FAIL: score preview does not show {want!r} as text")
    print("ok   HTML in a score is shown as text, never as elements")

    # Without rounds, scores and logs: a clear note instead of an empty or broken section.
    for want in ("no rounds yet", "no scores yet", "no logs yet"):
        if want not in wo["text"]:
            sys.exit(f"FAIL: empty job misses {want!r}: {wo['text']!r}")
    if wo["logButtons"] or wo["rounds"] or wo["scoreButtons"]:
        sys.exit(f"FAIL: empty job shows rounds, score or log buttons: {wo!r}")
    print("ok   a job without rounds, scores and logs says so")

    # Readable metadata line: every part is its own element, so the CSS flex gap
    # puts space between them. Bare text next to bare text would glue together
    # ("round 0no spec yet"), because adjacent text is one flex item.
    for name, items, want in (("with", w["meta"], ["ready", "low", "round 1", "PR", "spec written"]),
                              ("without", wo["meta"], ["rejected", "high", "round 0", "no spec yet"]),
                              ("card", r["card"], ["low", "round 2"])):
        if [i["text"] for i in items] != want or any(i["tag"] == "#text" for i in items):
            sys.exit(f"FAIL: meta line ({name}) parts are not separate elements: {items!r}")
    print("ok   metadata line parts are separate items (readable)")


def test_dashboard(proj):
    """Start dashboard.py (--port 0) on the finished test project's jobs and poke at it over HTTP.

    Checks: the page and its security headers, the job list, one job's details, one log,
    the scores (issue #28: list with labels, fetch, 2 MB cut, refused names and symlinks,
    a job without scores), path-traversal attempts (must give 400/404), a wrong Host header
    (400), a broken job.json (skipped, not a crash), and a clean stop on Ctrl+C (Ctrl+Break
    on Windows).
    The server process is always stopped, also when a check fails.
    """
    print("== dashboard")
    # A half-written job.json must be skipped, not break the list.
    (proj / "factory/jobs/099-broken").mkdir()
    (proj / "factory/jobs/099-broken/job.json").write_text("{not json")

    # A missing jobs folder (in a container: the volume is not mounted) must stop at once with a clear message.
    r = run(sys.executable, DASHBOARD, "--jobs", str(proj / "no-such-folder"), "--port", "0", check=False)
    if r.returncode == 0 or "jobs folder not found" not in (r.stderr or ""):
        sys.exit(f"FAIL: dashboard with a missing jobs folder: exit {r.returncode} {r.stderr!r}")
    print("ok   dashboard refuses a missing jobs folder with a clear message")

    # Extra score files in job 1 (issue #28). The fake judges already wrote
    # scores/job-quality.md ("LABEL: approve"). We add hostile and edge cases:
    #   big.md       bigger than the cap: must be listed and served cut (start kept);
    #   Bad_Name.md  a name that does not match the pattern: neither listed nor served;
    #   outside.md   a symlink to a file outside factory/jobs;
    #   leak.md      a symlink to ../job.json (inside factory/jobs, but not in scores/).
    # Both symlinks must be neither listed nor served. Making a symlink can fail on Windows
    # without extra rights; then we skip only the symlink checks.
    # DASH_SCORE_CAP in dashboard.py (2 MB). We do not import the dashboard for it:
    # the test talks to it over HTTP only, like the page does.
    cap = 2 * 1024 * 1024
    job1 = next(d for d in sorted((proj / "factory/jobs").iterdir()) if d.name.startswith("001-"))
    sdir = job1 / "scores"
    (sdir / "big.md").write_text("LABEL: approve\n" + "x" * (cap + 100), encoding="utf-8")
    (sdir / "Bad_Name.md").write_text("LABEL: approve\n", encoding="utf-8")
    (proj / "secret.md").write_text("LABEL: secret\nsecret\n", encoding="utf-8")
    try:
        (sdir / "outside.md").symlink_to(proj / "secret.md")
        (sdir / "leak.md").symlink_to(pathlib.Path("..") / "job.json")
        symlinks = True
    except OSError:
        symlinks = False
        print("skip score symlink checks: cannot make symlinks here (Windows without rights?)")
    extra = [sdir / n for n in ("big.md", "Bad_Name.md", "outside.md", "leak.md")] + [proj / "secret.md"]
    # Every test job has scores, so we move the scores/ folder of the last job aside for a
    # moment: that job must then give "scores": []. We put it back in the `finally` below,
    # together with removing the extra files, because later tests run the factory again.
    no_scores = sorted(d for d in (proj / "factory/jobs").iterdir() if (d / "scores").is_dir())[-1]
    parked = no_scores / "scores-parked-by-test"
    (no_scores / "scores").rename(parked)

    # On Windows the child gets its own process group, so we can send it Ctrl+Break
    # without hitting this test process. On Linux/macOS we send SIGINT (= Ctrl+C).
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--jobs", str(proj / "factory/jobs"), "--port", "0"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            creationflags=flags)
    try:
        # The first stdout line is "dashboard: http://127.0.0.1:<port>/" (port 0 = any free port).
        line = proc.stdout.readline().strip()
        if not line.startswith("dashboard: http://127.0.0.1:"):
            proc.kill()
            sys.exit(f"FAIL: dashboard did not start: {line!r}\n{proc.stderr.read()}")
        base = line.split(" ", 1)[1].rstrip("/")

        def get(path, host=None):
            """GET base+path. Returns (status, headers, body text); HTTP errors are returned, not raised."""
            req = urllib.request.Request(base + path, headers={"Host": host} if host else {})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.headers, r.read().decode("utf-8")
            except urllib.error.HTTPError as e:
                return e.code, e.headers, e.read().decode("utf-8")

        # The page, with its security headers.
        st, h, body = get("/")
        if st != 200 or "<html" not in body or "default-src 'none'" not in (h["Content-Security-Policy"] or "") \
                or h["X-Content-Type-Options"] != "nosniff" or h["Cache-Control"] != "no-store":
            sys.exit(f"FAIL: dashboard page: {st} {dict(h)}")
        # Job text must be shown as text. The comments may mention innerHTML; code would write ".innerHTML".
        if ".innerHTML" in body:
            sys.exit("FAIL: the dashboard page must not use innerHTML")
        # No npm, no CDN (issue #26): the page may not load an external script or stylesheet.
        if "<script src" in body or "<link" in body:
            sys.exit("FAIL: the dashboard page must not load an external script or stylesheet")
        print("ok   dashboard serves the page with CSP, nosniff and no-store")

        # The job list: the three jobs (the broken one skipped) and all twelve states in order.
        st, _, body = get("/api/jobs")
        data = json.loads(body)
        # The dashboard keeps its own copy of the state names (it may not import the orchestrator).
        # Read the real list from bin/factory, so the two cannot drift apart unnoticed.
        # Loading bin/factory only defines things; main() runs only when it is started as a script.
        import importlib.machinery, importlib.util
        loader = importlib.machinery.SourceFileLoader("factory_under_test", str(FACTORY))
        orchestrator = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(orchestrator)
        want_states = list(orchestrator.TRANSITIONS)
        if st != 200 or data["states"] != want_states or not data.get("generated"):
            sys.exit(f"FAIL: /api/jobs states: {st} {data.get('states')}")
        ids = [j["id"] for j in data["jobs"]]
        if len(ids) != 3 or any(set(j) != {"id", "issue", "title", "state", "risk", "round", "pr"} for j in data["jobs"]):
            sys.exit(f"FAIL: /api/jobs jobs: {data['jobs']}")
        first = next(j for j in data["jobs"] if j["issue"] == 1)
        if first["state"] != "ready" or not (first["pr"] or "").startswith("http"):
            sys.exit(f"FAIL: /api/jobs job 1: {first}")
        print("ok   /api/jobs lists 3 jobs (broken job.json skipped) and the 12 states")

        # One job's details: history, rounds with gate and reviews, and the log names.
        jid = first["id"]
        st, _, body = get(f"/api/jobs/{jid}")
        d = json.loads(body)
        r1 = d["rounds"][0] if d.get("rounds") else {}
        if st != 200 or not d["history"] or r1.get("round") != 1 or r1.get("gate") != "PASS" \
                or r1.get("reviews") != {"code": "PASS"} or "Built it." not in (r1.get("build") or "") \
                or "builder-round1.log" not in d["logs"] or d["has_spec"] is not True:
            sys.exit(f"FAIL: /api/jobs/{jid}: {st} {d}")
        print("ok   /api/jobs/<id> gives history, rounds (gate, reviews) and logs")

        # One log: the orchestrator writes "exit <code>" on the first line of every log.
        st, h, body = get(f"/api/jobs/{jid}/logs/builder-round1.log")
        if st != 200 or not body.startswith("exit") or not h["Content-Type"].startswith("text/plain"):
            sys.exit(f"FAIL: log fetch: {st} {body[:80]!r}")
        print("ok   a log can be fetched as plain text")

        # Scores (issue #28): the list in the details, with the LABEL value from each file.
        listed = {s["name"]: s for s in d.get("scores", [])}
        want = {"name": "job-quality.md", "scorer": "job-quality", "label": "approve"}
        if listed.get("job-quality.md") != want or "big.md" not in listed:
            sys.exit(f"FAIL: /api/jobs/{jid} scores: {d.get('scores')}")
        for hidden in ("Bad_Name.md", "outside.md", "leak.md"):
            if hidden in listed:
                sys.exit(f"FAIL: {hidden} must not be listed: {d['scores']}")
        print("ok   /api/jobs/<id> lists score files with their label, not bad names or symlinks")

        # One score as plain text; a big one is cut to the first `cap` bytes with a note on top.
        st, h, body = get(f"/api/jobs/{jid}/scores/job-quality.md")
        if st != 200 or not body.startswith("LABEL:") or not h["Content-Type"].startswith("text/plain"):
            sys.exit(f"FAIL: score fetch: {st} {body[:80]!r}")
        st, _, body = get(f"/api/jobs/{jid}/scores/big.md")
        note, _, rest = body.partition("\n")
        if st != 200 or not note.startswith("[score file is") or not rest.startswith("LABEL: approve") \
                or len(rest.encode("utf-8")) != cap:
            sys.exit(f"FAIL: big score: {st} {note!r} {len(rest)}")
        print("ok   a score can be fetched as plain text; a big one is cut with a note")

        # A job without a scores/ folder gives an empty list, not an error.
        st, _, body = get(f"/api/jobs/{no_scores.name}")
        if st != 200 or json.loads(body).get("scores") != []:
            sys.exit(f"FAIL: job without scores: {st} {body[:200]}")
        print("ok   a job without scores/ gives an empty scores list")

        # Traversal attempts and unknown names. None may read a file; all must give 400 or 404.
        bad = {
            "/api/jobs/..": 400,
            "/api/jobs/%2e%2e": 400,
            f"/api/jobs/{jid}%2F..%2F..": 400,
            "/api/jobs/%5Cetc": 400,
            "/api/jobs/%2Fetc%2Fpasswd": 400,
            "/api/jobs/C:%5Cwindows": 400,
            "/api/jobs/999-nope": 404,
            f"/api/jobs/{jid}/logs/..%2F..%2Fjob.json": 400,
            f"/api/jobs/{jid}/logs/..%5Cjob.json": 400,
            f"/api/jobs/{jid}/logs/%2Fetc%2Fpasswd": 400,
            f"/api/jobs/{jid}/logs/nope-round9.log": 404,
            f"/api/jobs/{jid}/logs/../../job.json": 404,   # extra path steps: no route matches
            f"/api/jobs/{jid}/scores/..%2Fjob.json": 400,
            f"/api/jobs/{jid}/scores/..%5Cjob.json": 400,
            f"/api/jobs/{jid}/scores/%2Fetc%2Fpasswd": 400,
            f"/api/jobs/{jid}/scores/..": 400,
            f"/api/jobs/{jid}/scores/Bad_Name.md": 400,    # exists, but the name does not match
            f"/api/jobs/{jid}/scores/nope.md": 404,
            **({f"/api/jobs/{jid}/scores/outside.md": 400,   # symlink to outside factory/jobs
                f"/api/jobs/{jid}/scores/leak.md": 400}      # symlink to ../job.json
               if symlinks else {}),
            "/api/jobs/099-broken": 404,                      # exists, but job.json is unreadable
            "/nope": 404,
        }
        for path, want in bad.items():
            st, _, body = get(path)
            if st != want or "error" not in json.loads(body):
                sys.exit(f"FAIL: {path} gave {st}, want {want}: {body[:200]}")
        print(f"ok   {len(bad)} traversal / unknown-name requests are refused")

        # DNS-rebinding guard: on loopback only localhost / 127.0.0.1 / [::1] are accepted as Host.
        st, _, _ = get("/api/jobs", host="evil.example:80")
        st_ok, _, _ = get("/api/jobs", host="localhost:8000")
        if st != 400 or st_ok != 200:
            sys.exit(f"FAIL: Host check: evil={st} localhost={st_ok}")
        print("ok   a foreign Host header is refused")
    finally:
        # Undo the score setup from above, so later tests see the jobs as the factory left them.
        parked.rename(no_scores / "scores")
        for f in extra:
            f.unlink(missing_ok=True)
        # Ctrl+C (Ctrl+Break on Windows) must stop the server cleanly: exit 0, no traceback.
        no_console = False
        if proc.poll() is None:
            try:
                proc.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
            except OSError:
                # Windows without a console (e.g. a detached service) cannot send Ctrl+Break.
                # Then we can only kill the server, and cannot check the clean stop here.
                no_console = True
                proc.kill()
        try:
            out, err = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            sys.exit("FAIL: dashboard did not stop on Ctrl+C")
    if no_console:
        print("skip clean-stop check: no console to send Ctrl+Break to (Windows)")
        return
    if proc.returncode != 0 or "Traceback" in err:
        sys.exit(f"FAIL: dashboard stop: exit {proc.returncode}\n{err[-800:]}")
    print("ok   dashboard stops cleanly on Ctrl+C")


main()
