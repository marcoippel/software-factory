#!/usr/bin/env python3
"""Harness adapter: Claude Code, headless.

Contract (see adapters/README.md): the orchestrator sets
  FACTORY_PROMPT_FILE  file with the full prompt
  FACTORY_WORKDIR      directory to work in
  FACTORY_MODEL        model name (harness-specific)
  FACTORY_TOOLS        comma-separated allowed tools (harness-specific syntax)
  FACTORY_OUT          file the agent must write its result to
Exit code 0 = the harness ran. Whether the work is good is decided by the orchestrator.
"""
import os
import shutil
import subprocess
import sys

env = os.environ
prompt_file, workdir = env["FACTORY_PROMPT_FILE"], env["FACTORY_WORKDIR"]

args = ["-p", "--permission-mode", "acceptEdits", "--output-format", "text"]
if env.get("FACTORY_MODEL"):
    args += ["--model", env["FACTORY_MODEL"]]
if env.get("FACTORY_TOOLS"):
    args += ["--allowedTools", *env["FACTORY_TOOLS"].split(",")]

# shutil.which finds claude.cmd / claude.exe on Windows too.
claude = shutil.which("claude")
if not claude:
    sys.exit("claude CLI not found on PATH")

# NOTE: flags and stdin-prompt behaviour are to be verified against the installed Claude Code version.
with open(prompt_file, "rb") as prompt:
    sys.exit(subprocess.run([claude, *args], stdin=prompt, cwd=workdir).returncode)
