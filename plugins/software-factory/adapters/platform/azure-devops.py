#!/usr/bin/env python3
"""Platform adapter: Azure DevOps. STUB - not implemented yet.

Implement the same subcommands as github.py using `az boards` / `az repos pr`
(work items instead of issues, tags instead of labels, PRs with --draft).
`pr-auto-merge` is not supported yet either. Because this stub exits 2 for every
subcommand, a project with `auto_merge: low` still reaches "ready"; the orchestrator
then tells the human to merge by hand.
`issue-comments` (used for the `revise` label on a spec) is not supported yet. The stub
exits 2, so a revise request just keeps the job waiting in spec_review, with a warning,
and the label stays on the work item.
"""
import sys

# Fail loudly instead of pretending to work: a non-zero exit makes the orchestrator stop with an error.
print("platform adapter 'azure-devops' is not implemented yet (see adapters/README.md)", file=sys.stderr)
sys.exit(2)
