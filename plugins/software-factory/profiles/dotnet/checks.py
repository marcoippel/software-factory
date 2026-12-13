#!/usr/bin/env python3
"""Project checks for the software factory gate. Must exit non-zero when anything is wrong.

What is this? After the builder agent is done, the orchestrator runs this script
as the "gate". It is plain code, not AI: if it exits with 0 the work may go on to
review, if it exits non-zero the builder gets another round to fix it.

Fill in / adjust for this project, then verify it passes on the main branch.
Runs on Windows, Linux and macOS.
"""
import glob
import os
import subprocess
import sys

# Which solution to check: take FACTORY_SOLUTION if set, else the first *.sln in the current folder.
sln = os.environ.get("FACTORY_SOLUTION") or next(iter(sorted(glob.glob("*.sln"))), None)
if not sln:
    sys.exit("No .sln found. Set FACTORY_SOLUTION or edit factory/checks.py")

# The steps run in order and we stop at the first failure.
for cmd in (
    # Download the NuGet packages once. Later steps use --no-restore / --no-build so nothing is done twice.
    ["dotnet", "restore", sln],
    # Release build; -warnaserror turns compiler warnings into errors so they cannot pile up.
    ["dotnet", "build", sln, "--no-restore", "-c", "Release", "-warnaserror"],
    # Run the unit tests on what was just built.
    ["dotnet", "test", sln, "--no-build", "-c", "Release"],
    # Fail if the code is not formatted to the project's style, but do not change any file.
    ["dotnet", "format", sln, "--verify-no-changes", "--no-restore"],
):
    print("+", " ".join(cmd), flush=True)  # show the command in the log, like `set -x` in a shell
    rc = subprocess.run(cmd).returncode
    if rc:
        sys.exit(rc)  # pass the failing exit code on, so the orchestrator sees "checks failed"
