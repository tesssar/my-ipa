#!/usr/bin/env python3
"""Keep the scheduled workflow enabled.

GitHub automatically disables a repository's scheduled workflows after 60 days
with no repository activity (a push counts as activity). This script bumps
`keepalive.json` and pushes that commit once the recorded date is at least
KEEPALIVE_DAYS (default 30) days old, so there is always a fresh push well
inside GitHub's 60-day window.

Usage:
    python3 scripts/keepalive.py            # bump + commit + push only when due
    python3 scripts/keepalive.py --dry-run  # report only, change nothing
    python3 scripts/keepalive.py --force    # treat as due even if it is not
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "keepalive.json"
TZ_CN = timezone(timedelta(hours=8))
KEEPALIVE_DAYS = int(os.environ.get("KEEPALIVE_DAYS", "30"))


def git(*args: str) -> int:
    return subprocess.run(["git", *args], cwd=ROOT).returncode


def main() -> int:
    dry_run = "--dry-run" in sys.argv[1:]
    force = "--force" in sys.argv[1:]

    today = datetime.now(TZ_CN).date()
    last = None
    try:
        raw = json.loads(STATE.read_text("utf-8"))
        last = date.fromisoformat(str(raw.get("last_keepalive", "")))
    except Exception:
        last = None

    days_since = (today - last).days if last else None
    due = force or days_since is None or days_since >= KEEPALIVE_DAYS
    if not due:
        print(f"keepalive: last bump {last} ({days_since}d ago); "
              f"next bump after {KEEPALIVE_DAYS}d - nothing to do")
        return 0

    print(f"keepalive: due ({last} -> {today})")
    if dry_run:
        print("keepalive: dry run, nothing written or pushed")
        return 0

    STATE.write_text(
        json.dumps(
            {
                "last_keepalive": today.isoformat(),
                "note": "Auto-bumped by scripts/keepalive.py so GitHub keeps the schedule enabled.",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        "utf-8",
    )

    git("config", "user.name", "github-actions[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    if git("add", "keepalive.json") != 0:
        print("keepalive: git add failed", file=sys.stderr)
        return 1
    if git("diff", "--cached", "--quiet") == 0:
        print("keepalive: no change to commit")
        return 0
    if git("commit", "-m", f"chore(keepalive): {today.isoformat()}") != 0:
        print("keepalive: git commit failed", file=sys.stderr)
        return 1
    if git("push", "origin", "HEAD:main") != 0:
        print("keepalive: git push failed (needs Actions 'Read and write' workflow "
              "permission or contents: write)", file=sys.stderr)
        return 1
    print("keepalive: pushed keepalive.json bump")
    return 0


if __name__ == "__main__":
    sys.exit(main())
