#!/usr/bin/env python3
"""Fail when the plugin version is inconsistent.

Checks that .claude-plugin/marketplace.json and plugin.json agree on the version, and,
when run for a tag (GITHUB_REF_NAME=vX.Y.Z), that the tag matches too.
"""
import json
import os
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
market = json.loads((root / ".claude-plugin/marketplace.json").read_text())
errors = []
for entry in market["plugins"]:
    pj = root / entry["source"] / ".claude-plugin/plugin.json"
    plugin = json.loads(pj.read_text())
    if plugin["name"] != entry["name"]:
        errors.append(f"name mismatch: marketplace {entry['name']!r} vs plugin.json {plugin['name']!r}")
    if plugin["version"] != entry.get("version"):
        errors.append(f"{entry['name']}: marketplace says {entry.get('version')!r}, plugin.json says {plugin['version']!r}")
    if not re.fullmatch(r"\d+\.\d+\.\d+", plugin["version"]):
        errors.append(f"{entry['name']}: version {plugin['version']!r} is not X.Y.Z")
    tag = os.environ.get("GITHUB_REF_NAME", "")
    if os.environ.get("GITHUB_REF_TYPE") == "tag" and tag != f"v{plugin['version']}":
        errors.append(f"tag {tag!r} does not match plugin version v{plugin['version']}")

if errors:
    print("\n".join(f"ERROR: {e}" for e in errors), file=sys.stderr)
    sys.exit(1)
print("versions consistent:", ", ".join(f"{e['name']} {e.get('version')}" for e in market["plugins"]))
