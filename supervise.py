"""Run a CARLA job, and restart it when it crashes or gets stuck.

    python supervise.py --log eval.log --watch live.txt --stall 300 -- python leaderboard_evaluator.py ... --resume=True

The job counts as stuck when neither its output nor any --watch file has changed for --stall seconds. Everything the job
started is then killed, including CARLA servers in their own session, and the job runs again. So the job must be able to
resume by itself, as Bench2Drive does with --resume=True and a --checkpoint. It works on x86 and ARM.
"""

from __future__ import annotations

import argparse
import datetime
import subprocess
import sys
import time
from pathlib import Path

import psutil


def family(root: psutil.Process, known: dict[int, psutil.Process]) -> None:
    """Remember every process the job has started. Children that detach later stay in `known`."""
    for proc in [root, *known.values()]:
        try:
            for child in proc.children(recursive=True):
                known.setdefault(child.pid, child)
        except psutil.NoSuchProcess:
            pass


def kill(procs: list[psutil.Process]) -> None:
    for proc in procs:
        try:  # psutil checks the start time, so a reused process id is never killed
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=20)


def newest(paths: list[Path]) -> float:
    return max((p.stat().st_mtime for p in paths if p.exists()), default=0.0)


def run_once(command: list[str], log: Path, watch: list[Path], stall: float) -> str:
    """Returns "done", "crashed" or "stuck"."""
    with open(log, "ab") as out:
        job = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT)
    known: dict[int, psutil.Process] = {}
    root = psutil.Process(job.pid)
    start = time.time()
    try:
        while job.poll() is None:
            family(root, known)
            if time.time() - max(start, newest([log, *watch])) > stall:
                return "stuck"
            time.sleep(1)
        return "done" if job.returncode == 0 else "crashed"
    finally:
        kill([root, *known.values()])
        job.wait()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--log", type=Path, required=True)
    p.add_argument("--watch", type=Path, nargs="*", default=[], help="files whose changes also count as progress")
    p.add_argument("--stall", type=float, default=300, help="seconds without progress before a restart")
    p.add_argument("--restarts", type=int, default=20)
    p.add_argument("command", nargs="+", help="put -- before the command")
    args = p.parse_args()
    for attempt in range(args.restarts + 1):
        result = run_once(args.command, args.log, args.watch, args.stall)
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"{now} run {attempt + 1}: {result}", flush=True)
        if result == "done":
            return
        time.sleep(5)
    sys.exit(f"gave up after {args.restarts} restarts")


if __name__ == "__main__":
    main()
