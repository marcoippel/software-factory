#!/usr/bin/env python3
"""Harness adapter: Claude Code, headless.

What is a harness adapter? It is the bridge between the orchestrator and one
AI tool. The orchestrator says "run this prompt in this folder". This script
turns that into a call to the `claude` command line. To use another AI tool,
write another script that honours the same environment variables.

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

# Flags for a non-interactive run:
#   -p                           "print" mode: run once, no chat, then exit
#   --permission-mode acceptEdits  let the agent edit files without asking a human
#   --output-format text         plain text output (the real result goes to FACTORY_OUT anyway)
args = ["-p", "--permission-mode", "acceptEdits", "--output-format", "text"]
if env.get("FACTORY_MODEL"):
    args += ["--model", env["FACTORY_MODEL"]]
if env.get("FACTORY_TOOLS"):
    # Only these tools may be used. This is the main safety fence around an agent,
    # e.g. a reviewer gets read access and `git diff`, but no way to edit the code.
    args += ["--allowedTools", *env["FACTORY_TOOLS"].split(",")]

# shutil.which finds claude.cmd / claude.exe on Windows too.
claude = shutil.which("claude")
if not claude:
    sys.exit("claude CLI not found on PATH")

# The prompt is fed through stdin instead of the command line. Prompts are long and a
# command line has a length limit (and quoting problems, especially on Windows).
# NOTE: flags and stdin-prompt behaviour are to be verified against the installed Claude Code version.
with open(prompt_file, "rb") as prompt:
    sys.exit(subprocess.run([claude, *args], stdin=prompt, cwd=workdir).returncode)
