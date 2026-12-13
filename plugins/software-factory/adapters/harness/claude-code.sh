#!/usr/bin/env bash
# Harness adapter: Claude Code, headless.
# Contract (see adapters/README.md): the orchestrator sets
#   FACTORY_PROMPT_FILE  file with the full prompt
#   FACTORY_WORKDIR      directory to work in
#   FACTORY_MODEL        model name (harness-specific)
#   FACTORY_TOOLS        comma-separated allowed tools (harness-specific syntax)
#   FACTORY_OUT          file the agent must write its result to
# Exit code 0 = the harness ran. Whether the work is good is decided by the orchestrator.
set -euo pipefail
: "${FACTORY_PROMPT_FILE:?}" "${FACTORY_WORKDIR:?}"
cd "$FACTORY_WORKDIR"

args=(-p --permission-mode acceptEdits --output-format text)
[ -n "${FACTORY_MODEL:-}" ] && args+=(--model "$FACTORY_MODEL")
if [ -n "${FACTORY_TOOLS:-}" ]; then
  IFS=',' read -r -a tools <<< "$FACTORY_TOOLS"
  args+=(--allowedTools "${tools[@]}")
fi

# NOTE: flags and stdin-prompt behaviour are to be verified against the installed Claude Code version.
exec claude "${args[@]}" < "$FACTORY_PROMPT_FILE"
