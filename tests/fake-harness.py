#!/usr/bin/env python3
"""Fake harness adapter for tests: behaves like agents without any AI.

The real harness adapter starts an AI agent. This one just writes the files a
well-behaved agent would write, so the orchestrator can be tested quickly, for
free and with the same result every time. The issue title steers the scenario:
  "BREAK"   in the title -> the builder leaves a file that makes checks.py fail
  "PROTECT" in the title -> the builder touches a protected path (a workflow file)
The judges (roles starting with "scorer-") grade "approve" unless the title has BREAK or PROTECT
(then "block"). The scorer called "scorer-flaky" answers without a label, to test "unreadable".
"""
import os
import pathlib
import sys
import time

env = os.environ  # the orchestrator passes everything through FACTORY_* variables
role, out = env["FACTORY_ROLE"], pathlib.Path(env["FACTORY_OUT"])
# The first "# Issue ..." line of issue.md holds the issue title; the scenarios key off it.
title = next(l for l in (pathlib.Path(env["FACTORY_JOB_DIR"]) / "issue.md").read_text(encoding="utf-8").splitlines()
             if l.startswith("# Issue"))

if role == "intake":
    # Always accept, low risk, no special surfaces -> only the "code" reviewer runs.
    out.write_text("DECISION: ACCEPT\nRISK: low\nSURFACES: none\n\n## Reason\nfine\n")
elif role == "spec-writer":
    out.write_text("# Spec\nDo the thing.\n")
    # Also leave a file in the worktree, so there is something for the spec commit.
    pathlib.Path("spec-file.md").write_text("spec\n")
elif role == "builder":
    # A new file on every call (the timestamp), so each round really changes the branch.
    pathlib.Path("feature.txt").write_text(f"work {time.time_ns()}\n")
    if "BREAK" in title:
        # checks.py in the test project fails when this file exists.
        pathlib.Path("BROKEN").touch()
    if "PROTECT" in title:
        # The test config protects .github/workflows/*, so the gate must fail on this.
        pathlib.Path(".github/workflows").mkdir(parents=True, exist_ok=True)
        pathlib.Path(".github/workflows/ci.yml").write_text("x\n")
    out.write_text("Built it.\n")
elif role.startswith("reviewer-"):
    # Every reviewer approves. (Failing reviews are not covered by this test yet.)
    out.write_text("VERDICT: PASS\n\nLooks fine.\n")
elif role == "scorer-flaky":
    # A judge that ignores the answer format: the orchestrator must count this as score 0.
    out.write_text("I think it is fine, no label from me.\n")
elif role.startswith("scorer-"):
    # Same label values as the default scorers. Bad titles get the lowest grade.
    bad = "BREAK" in title or "PROTECT" in title
    out.write_text(f"LABEL: {'block' if bad else 'approve'}\n\nFake judge says so.\n")
else:
    sys.exit(f"unknown role {role}")
