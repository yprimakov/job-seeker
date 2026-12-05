"""One command for the whole job search run.

Chains the existing stage scripts in order so a daily run is a single call:

    scrape   -> linkedin_scraper.py (one call per --query)
    process  -> process_queue.py (role fit gate applies when ROLE_FIT_ENABLED=1)
    submit   -> submit_applications.py --all-tailored, then submit_ats.py --all-tailored
    after    -> response_tracker.py, then followup.py --dry-run

Submitting only happens when --submit is passed, so a plain run stops at
tailored applications for review. --dry-run prints the plan and runs nothing.
Each run appends one line to jobs/pipeline_runs.jsonl with per-stage results.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PIPELINE_DIR = Path(__file__).parent
REPO_ROOT = PIPELINE_DIR.parent
RUN_LOG = REPO_ROOT / "jobs" / "pipeline_runs.jsonl"
STAGES = ["scrape", "process", "submit", "after"]


def build_plan(args: argparse.Namespace) -> list[tuple[str, list[str]]]:
    """Return (stage, argv) steps for the stages selected by the args."""
    py = sys.executable
    plan: list[tuple[str, list[str]]] = []
    start = STAGES.index(args.start_at)
    stop = STAGES.index(args.stop_after)
    selected = STAGES[start : stop + 1]

    if "scrape" in selected:
        for q in args.query:
            cmd = [py, "linkedin_scraper.py", "--query", q,
                   "--pages", str(args.pages), "--date-posted", args.date_posted]
            if args.remote:
                cmd.append("--remote")
            if args.easy_apply:
                cmd.append("--easy-apply")
            plan.append(("scrape", cmd))
    if "process" in selected:
        plan.append(("process", [py, "process_queue.py"]))
    if "submit" in selected and args.submit:
        plan.append(("submit", [py, "submit_applications.py", "--all-tailored"]))
        plan.append(("submit", [py, "submit_ats.py", "--all-tailored"]))
    if "after" in selected:
        plan.append(("after", [py, "response_tracker.py"]))
        plan.append(("after", [py, "followup.py", "--dry-run"]))
    return plan


def run(plan: list[tuple[str, list[str]]], keep_going: bool) -> list[dict]:
    results = []
    for stage, cmd in plan:
        t0 = time.monotonic()
        print(f"\n=== [{stage}] {' '.join(cmd[1:])}", flush=True)
        code = subprocess.call(cmd, cwd=PIPELINE_DIR)
        results.append({"stage": stage, "cmd": cmd[1:], "exit": code,
                        "seconds": round(time.monotonic() - t0, 1)})
        if code != 0 and not keep_going:
            print(f"Stopping: [{stage}] exited {code}", flush=True)
            break
    return results


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--query", action="append", default=[],
                   help="LinkedIn search query; repeat for several.")
    p.add_argument("--pages", type=int, default=3)
    p.add_argument("--date-posted", default="today", choices=["today", "week", "month"])
    p.add_argument("--remote", action="store_true")
    p.add_argument("--easy-apply", action="store_true")
    p.add_argument("--submit", action="store_true",
                   help="Also run the submit stage. Off by default.")
    p.add_argument("--start-at", default="scrape", choices=STAGES)
    p.add_argument("--stop-after", default="after", choices=STAGES)
    p.add_argument("--keep-going", action="store_true",
                   help="Continue to later stages when one fails.")
    p.add_argument("--dry-run", action="store_true", help="Print the plan only.")
    args = p.parse_args(argv)
    if STAGES.index(args.start_at) > STAGES.index(args.stop_after):
        p.error("--start-at comes after --stop-after")
    if "scrape" in STAGES[STAGES.index(args.start_at):STAGES.index(args.stop_after) + 1] \
            and not args.query:
        p.error("scrape stage needs at least one --query (or use --start-at process)")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    plan = build_plan(args)
    if args.dry_run:
        for stage, cmd in plan:
            print(f"[{stage}] {' '.join(cmd[1:])}")
        if not args.submit:
            print("(submit stage skipped: pass --submit to include it)")
        return 0
    started = datetime.now(timezone.utc).isoformat()
    results = run(plan, args.keep_going)
    RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
    with RUN_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"started": started, "submit": args.submit,
                            "steps": results}) + "\n")
    failed = [r for r in results if r["exit"] != 0]
    print(f"\nDone: {len(results)} steps, {len(failed)} failed. Log: {RUN_LOG}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
