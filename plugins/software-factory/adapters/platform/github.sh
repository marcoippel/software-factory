#!/usr/bin/env bash
# Platform adapter: GitHub, through the authenticated `gh` CLI. Run from the repository root.
# Contract (see adapters/README.md). Subcommands:
#   issues <label>                       JSON list [{number,title,labels}] of open issues with that label
#   issue <n>                            JSON {number,title,body,labels,author,state}
#   comment <n> <file>                   comment on the issue
#   label <n> add|remove <name>
#   pr-create <branch> <base> <title> <body-file>   create a DRAFT pull request, print its URL
#   pr-comment <pr-url> <file>
#   ensure-labels <name>...              create labels if missing
set -euo pipefail
cmd="${1:-}"; shift || true
case "$cmd" in
  issues)  gh issue list --label "$1" --state open --limit 50 --json number,title,labels ;;
  issue)   gh issue view "$1" --json number,title,body,labels,author,state ;;
  comment) gh issue comment "$1" --body-file "$2" >/dev/null ;;
  label)
    case "$2" in
      add)    gh issue edit "$1" --add-label "$3" >/dev/null ;;
      remove) gh issue edit "$1" --remove-label "$3" >/dev/null ;;
      *) echo "label: add|remove" >&2; exit 64 ;;
    esac ;;
  pr-create) gh pr create --draft --head "$1" --base "$2" --title "$3" --body-file "$4" ;;
  pr-comment) gh pr comment "$1" --body-file "$2" >/dev/null ;;
  ensure-labels) for l in "$@"; do gh label create "$l" --force >/dev/null; done ;;
  *) echo "unknown subcommand: $cmd" >&2; exit 64 ;;
esac
