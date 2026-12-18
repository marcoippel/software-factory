#!/usr/bin/env python3
"""Notify adapter: Telegram, via the Bot API.

What is a notify adapter?
  The orchestrator calls this script whenever something worth reporting happens:
  a PR is ready, a spec waits for a human to approve it, a job needs human
  help, or a job crashed unexpectedly.
  To use a different messaging service, write another script with the same
  interface and change `notify: telegram` in factory/factory.yaml.

Contract (see adapters/README.md):
  notify <event> <job_id> <issue_number> <title> <pr_url_or_dash> <detail>

  event         one of: ready, spec_ready, needs_human, failed
                (spec_ready = a spec waits for the label that approves it)
  job_id        e.g. 042-add-dark-mode-support
  issue_number  integer
  title         the issue title
  pr_url_or_dash  the GitHub PR URL, or "-" when there is no PR yet
  detail        a short summary line (verdicts, reason, error snippet)

  Exit 0 on success (or when the message is optional and sending fails).
  The orchestrator ignores the exit code; a failed notification never kills a job.

Required environment variables (put these in your K8s secret):
  TELEGRAM_BOT_TOKEN   the token BotFather gave you (e.g. 123456:ABC-…)
  TELEGRAM_CHAT_ID     the chat or channel ID to send to
                       (send /start to @userinfobot to find your personal ID;
                        for a channel use the channel's numeric ID starting with -100)

How to get a bot token:
  1. Open Telegram, search for @BotFather.
  2. Send /newbot and follow the prompts.
  3. Copy the token BotFather gives you into TELEGRAM_BOT_TOKEN.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

# Emoji per event, so the message is instantly recognisable in the chat.
EMOJI = {
    "ready":       "✅",
    "spec_ready":  "📝",
    "needs_human": "⚠️",
    "failed":      "❌",
}

# Human-readable headline per event.
HEADLINE = {
    "ready":       "PR ready for review",
    "spec_ready":  "Spec waiting for approval",
    "needs_human": "Needs human help",
    "failed":      "Job failed",
}


def send(token: str, chat_id: str, text: str) -> None:
    """Send a message via the Telegram Bot API.

    Uses HTML parse mode so we can use <b>, <i> and <code> in the message.
    Raises urllib.error.URLError when the network is unreachable, and
    urllib.error.HTTPError when the API rejects the request (e.g. wrong token).
    """
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        # HTML mode: safe with our controlled input (no user-supplied HTML).
        "parse_mode": "HTML",
        # Do not embed a large preview card for the PR link.
        "disable_web_page_preview": True,
    }).encode()
    req = urllib.request.Request(url, data=payload,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()  # consume the body so the connection is released cleanly


def build_message(event: str, job_id: str, issue: str, title: str,
                  pr: str, detail: str) -> str:
    """Format the notification text with HTML markup.

    The structure is always:
      {emoji} <b>{headline}</b>
      Issue #N · {title}
      {detail line}
      PR: {url}      (only when a PR exists)
      Job: {job_id}
    """
    emoji = EMOJI.get(event, "ℹ️")
    headline = HEADLINE.get(event, event)

    lines = [
        f"{emoji} <b>{headline}</b>",
        f"Issue #{issue} · {title}",
    ]

    if detail and detail != "-":
        lines.append(detail)

    if pr and pr != "-":
        lines.append(f'PR: <a href="{pr}">{pr}</a>')

    lines.append(f"Job: <code>{job_id}</code>")

    return "\n".join(lines)


def main(argv: list[str]) -> None:
    """Entry point. Expects six positional arguments (see module docstring)."""
    if len(argv) < 6:
        print("usage: telegram.py <event> <job_id> <issue> <title> <pr> <detail>",
              file=sys.stderr)
        sys.exit(64)

    event, job_id, issue, title, pr, detail = argv[0], argv[1], argv[2], argv[3], argv[4], argv[5]

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    if not token or not chat_id:
        # Warn but do not crash — a missing config is not worth killing a job.
        print("telegram: TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set, skipping",
              file=sys.stderr)
        sys.exit(0)

    text = build_message(event, job_id, issue, title, pr, detail)

    try:
        send(token, chat_id, text)
        print(f"telegram: sent '{event}' for job {job_id}")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
        # Network or API errors should not block the factory. Log and continue.
        print(f"telegram: failed to send notification: {e}", file=sys.stderr)
        sys.exit(0)


# Only run when started as a script. Tests import this file to check
# build_message(); then nothing may be sent and sys.exit() may not be called.
if __name__ == "__main__":
    main(sys.argv[1:])
