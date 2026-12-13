#!/usr/bin/env python3
"""Harness adapter: OpenAI Codex CLI. STUB - not implemented yet.

Implement the contract from adapters/README.md: read FACTORY_PROMPT_FILE, run the agent in
FACTORY_WORKDIR with FACTORY_MODEL, and make sure it writes FACTORY_OUT.
To be researched first: headless invocation, tool/permission restriction, model names.
"""
import sys

# Fail loudly instead of pretending to work: exit code 2 tells the orchestrator the agent never ran,
# so the job is parked as "failed" rather than silently producing nothing.
print("harness adapter 'codex' is not implemented yet (see adapters/README.md)", file=sys.stderr)
sys.exit(2)
