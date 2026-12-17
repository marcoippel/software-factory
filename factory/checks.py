#!/usr/bin/env python3
"""Project checks for the software factory gate. Must exit non-zero when anything is wrong.

This project is a Python CLI plugin. The only automated check we have today is
the end-to-end test suite (tests/e2e.py). The gate runs it; if anything fails
the builder gets another round to fix the problem.

The test suite uses a fake harness and fake platform adapter, so no real API
calls are made and no network is needed.
"""
import subprocess
import sys
from pathlib import Path

# The repo root is the working directory when the gate runs (the job's worktree).
# tests/e2e.py lives here directly.
tests_dir = Path(__file__).parent.parent / "tests"
e2e = tests_dir / "e2e.py"

if not e2e.exists():
    sys.exit(f"tests/e2e.py not found at {e2e}")

print(f"+ python3 {e2e}", flush=True)
rc = subprocess.run([sys.executable, str(e2e)]).returncode
if rc:
    sys.exit(rc)
