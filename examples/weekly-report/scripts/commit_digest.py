#!/usr/bin/env python3
"""Print a compact digest of recent commits, grouped by day.

Zero-dependency helper bundled with the weekly-report example skill.

    python3 scripts/commit_digest.py --days 7
    python3 scripts/commit_digest.py --since 2026-12-15 --until 2026-12-21 --path src/api
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from collections import OrderedDict


def git_log(args):
    cmd = ["git", "log", "--date=short", "--pretty=format:%ad\t%h\t%s", "--no-merges"]
    if args.since:
        cmd.append(f"--since={args.since}")
    if args.until:
        cmd.append(f"--until={args.until}")
    if not args.since and not args.until:
        cmd.append(f"--since={args.days} days ago")
    if args.path:
        cmd.append("--")
        cmd.append(args.path)
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7, help="Look back this many days (default: 7).")
    parser.add_argument("--since", default=None, help="Git date, e.g. 2026-12-15 (overrides --days).")
    parser.add_argument("--until", default=None, help="Git date, e.g. 2026-12-21.")
    parser.add_argument("--path", default=None, help="Only commits touching this path.")
    args = parser.parse_args(argv)

    proc = git_log(args)
    if proc.returncode != 0:
        message = proc.stderr.strip() or "git log failed"
        if "not a git repository" in message:
            print("Not inside a Git repository. Run this from the project root, or pass notes instead.",
                  file=sys.stderr)
        else:
            print(message.splitlines()[0], file=sys.stderr)
        return 2

    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    if not lines:
        print("No commits found in the range.")
        return 0

    by_day = OrderedDict()
    for line in lines:
        day, short, subject = (line.split("\t", 2) + ["", ""])[:3]
        by_day.setdefault(day, []).append(f"{subject} ({short})")

    for day, commits in by_day.items():
        print(day)
        for commit in commits:
            print(f"  - {commit}")
    print(f"\n{len(lines)} commits in {len(by_day)} day(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
