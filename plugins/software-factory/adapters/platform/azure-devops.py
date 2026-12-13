#!/usr/bin/env python3
"""Platform adapter: Azure DevOps. STUB - not implemented yet.

Implement the same subcommands as github.py using `az boards` / `az repos pr`
(work items instead of issues, tags instead of labels, PRs with --draft).
"""
import sys

# Fail loudly instead of pretending to work: a non-zero exit makes the orchestrator stop with an error.
print("platform adapter 'azure-devops' is not implemented yet (see adapters/README.md)", file=sys.stderr)
sys.exit(2)
