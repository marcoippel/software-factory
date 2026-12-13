#!/usr/bin/env python3
"""Project checks for the software factory gate. Must exit non-zero when anything is wrong.

Fill in / adjust for this project, then verify it passes on the main branch.
Runs on Windows, Linux and macOS.
"""
import glob
import os
import subprocess
import sys

sln = os.environ.get("FACTORY_SOLUTION") or next(iter(sorted(glob.glob("*.sln"))), None)
if not sln:
    sys.exit("No .sln found. Set FACTORY_SOLUTION or edit factory/checks.py")

for cmd in (
    ["dotnet", "restore", sln],
    ["dotnet", "build", sln, "--no-restore", "-c", "Release", "-warnaserror"],
    ["dotnet", "test", sln, "--no-build", "-c", "Release"],
    ["dotnet", "format", sln, "--verify-no-changes", "--no-restore"],
):
    print("+", " ".join(cmd), flush=True)
    rc = subprocess.run(cmd).returncode
    if rc:
        sys.exit(rc)
