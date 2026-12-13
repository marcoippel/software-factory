#!/usr/bin/env python3
"""Fail when the plugin version is inconsistent.

Why? The version number lives in two files (marketplace.json and plugin.json).
If they disagree, users could install something different from what the
marketplace announces. CI runs this on every push; the release workflow runs it
again on a tag.

Checks that .claude-plugin/marketplace.json and plugin.json agree on the version, and,
when run for a tag (GITHUB_REF_NAME=vX.Y.Z), that the tag matches too.
"""
import json
import os
import pathlib
import re
import sys

# This file is in <repo>/scripts/, so the repo root is two levels up from the file.
root = pathlib.Path(__file__).resolve().parent.parent
market = json.loads((root / ".claude-plugin/marketplace.json").read_text())
errors = []  # collect all problems first, so one run reports everything that is wrong
for entry in market["plugins"]:
    # The marketplace points to the plugin folder ("source"); the plugin has its own manifest there.
    pj = root / entry["source"] / ".claude-plugin/plugin.json"
    plugin = json.loads(pj.read_text())
    if plugin["name"] != entry["name"]:
        errors.append(f"name mismatch: marketplace {entry['name']!r} vs plugin.json {plugin['name']!r}")
    if plugin["version"] != entry.get("version"):
        errors.append(f"{entry['name']}: marketplace says {entry.get('version')!r}, plugin.json says {plugin['version']!r}")
    if not re.fullmatch(r"\d+\.\d+\.\d+", plugin["version"]):
        errors.append(f"{entry['name']}: version {plugin['version']!r} is not X.Y.Z")
    # Only on a tag build (not on a branch): the tag name must be "v" + the plugin version.
    tag = os.environ.get("GITHUB_REF_NAME", "")
    if os.environ.get("GITHUB_REF_TYPE") == "tag" and tag != f"v{plugin['version']}":
        errors.append(f"tag {tag!r} does not match plugin version v{plugin['version']}")

if errors:
    print("\n".join(f"ERROR: {e}" for e in errors), file=sys.stderr)
    sys.exit(1)
print("versions consistent:", ", ".join(f"{e['name']} {e.get('version')}" for e in market["plugins"]))
