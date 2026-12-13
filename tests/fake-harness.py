#!/usr/bin/env python3
"""Fake harness adapter for tests: behaves like agents without any AI."""
import os
import pathlib
import sys
import time

env = os.environ
role, out = env["FACTORY_ROLE"], pathlib.Path(env["FACTORY_OUT"])
title = next(l for l in (pathlib.Path(env["FACTORY_JOB_DIR"]) / "issue.md").read_text(encoding="utf-8").splitlines()
             if l.startswith("# Issue"))

if role == "intake":
    out.write_text("DECISION: ACCEPT\nRISK: low\nSURFACES: none\n\n## Reason\nfine\n")
elif role == "spec-writer":
    out.write_text("# Spec\nDo the thing.\n")
    pathlib.Path("spec-file.md").write_text("spec\n")
elif role == "builder":
    pathlib.Path("feature.txt").write_text(f"work {time.time_ns()}\n")
    if "BREAK" in title:
        pathlib.Path("BROKEN").touch()
    if "PROTECT" in title:
        pathlib.Path(".github/workflows").mkdir(parents=True, exist_ok=True)
        pathlib.Path(".github/workflows/ci.yml").write_text("x\n")
    out.write_text("Built it.\n")
elif role.startswith("reviewer-"):
    out.write_text("VERDICT: PASS\n\nLooks fine.\n")
else:
    sys.exit(f"unknown role {role}")
