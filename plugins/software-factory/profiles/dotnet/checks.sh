#!/usr/bin/env bash
# Project checks for the software factory gate. Must exit non-zero when anything is wrong.
# Fill in / adjust for this project, then verify it passes on the main branch.
set -euo pipefail

SLN="${FACTORY_SOLUTION:-$(ls ./*.sln 2>/dev/null | head -n1)}"
[ -n "$SLN" ] || { echo "No .sln found. Set FACTORY_SOLUTION or edit factory/checks.sh" >&2; exit 1; }

dotnet restore "$SLN"
dotnet build "$SLN" --no-restore -c Release -warnaserror
dotnet test "$SLN" --no-build -c Release
dotnet format "$SLN" --verify-no-changes --no-restore
