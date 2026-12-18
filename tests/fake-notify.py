#!/usr/bin/env python3
"""Fake notify adapter for tests: writes each notification to a log file.

It takes the same arguments as adapters/notify/telegram.py:
  <event> <job_id> <issue_number> <title> <pr_url_or_dash> <detail>

Each call appends one JSON line {event, job_id, issue, detail} to the file named
in the FAKE_NOTIFY_LOG environment variable. The test reads that file afterwards,
to count how often each event was sent for each job.

Then it exits with code 1, on purpose. A real adapter can fail too (no network,
wrong token). The orchestrator must ignore that. Because this fake always fails,
every test that uses it also checks that a failing adapter never breaks a job.
"""
import json
import os
import sys

event, job_id, issue, _title, _pr, detail = sys.argv[1:7]
with open(os.environ["FAKE_NOTIFY_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"event": event, "job_id": job_id, "issue": issue, "detail": detail}) + "\n")
sys.exit(1)  # fail on purpose, see the docstring
