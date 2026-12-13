#!/usr/bin/env bash
# Fake harness adapter for tests: behaves like agents without any AI.
set -euo pipefail
title="$(grep -m1 '^# Issue' "$FACTORY_JOB_DIR/issue.md")"
case "$FACTORY_ROLE" in
  intake)
    printf 'DECISION: ACCEPT\nRISK: low\nSURFACES: none\n\n## Reason\nfine\n' > "$FACTORY_OUT" ;;
  spec-writer)
    printf '# Spec\nDo the thing.\n' > "$FACTORY_OUT"; echo spec > spec-file.md ;;
  builder)
    echo "work $(date +%s%N)" > feature.txt
    case "$title" in *BREAK*)   touch BROKEN ;; esac
    case "$title" in *PROTECT*) mkdir -p .github/workflows; echo x > .github/workflows/ci.yml ;; esac
    printf 'Built it.\n' > "$FACTORY_OUT" ;;
  reviewer-*)
    printf 'VERDICT: PASS\n\nLooks fine.\n' > "$FACTORY_OUT" ;;
  *) echo "unknown role $FACTORY_ROLE" >&2; exit 1 ;;
esac
