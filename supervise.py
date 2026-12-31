"""Run a CARLA job, and restart it when it crashes or gets stuck.

    python supervise.py --log eval.log --port 2000 --stall 180 -- python leaderboard_evaluator.py ... --resume=True

The job counts as stuck when, for --stall seconds, its output and any --watch file have not changed and, with --port, the
CARLA server on that port has not advanced to a new frame. If a CARLA server the job started dies while the job is still
running, the job is restarted at once. Everything the job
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


PROBE = """
import sys, carla
client = carla.Client("127.0.0.1", int(sys.argv[1]))
client.set_timeout(15)
print(client.get_world().get_snapshot().frame)
"""


class FrameProbe:
    """Asks a CARLA server for its frame number, in another process because a call to a stuck server can block."""

    def __init__(self, port: int, every: float = 20) -> None:
        self.port, self.every = port, every
        self.frame, self.changed, self.asked = "", 0.0, 0.0
        self.proc: subprocess.Popen[str] | None = None

    def last_change(self) -> float:
        if self.proc is None and time.time() - self.asked > self.every:
            command = [sys.executable, "-c", PROBE, str(self.port)]
            self.proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            self.asked = time.time()
        if self.proc is not None and self.proc.poll() is not None:
            frame = (self.proc.stdout.read() if self.proc.stdout else "").strip()
            if frame and frame != self.frame:
                self.frame, self.changed = frame, time.time()
            self.proc = None
        elif self.proc is not None and time.time() - self.asked > 40:
            self.proc.kill()
        return self.changed


def servers_alive(known: dict[int, psutil.Process]) -> bool:
    for proc in known.values():
        try:
            if proc.name().startswith("CarlaUE4-Linux") and proc.status() != psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            pass
    return False


def newest(paths: list[Path]) -> float:
    return max((p.stat().st_mtime for p in paths if p.exists()), default=0.0)


def run_once(command: list[str], log: Path, watch: list[Path], port: int, stall: float) -> str:
    """Returns "done", "crashed", "stuck" or "server died"."""
    with open(log, "ab") as out:
        job = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT)
    known: dict[int, psutil.Process] = {}
    root = psutil.Process(job.pid)
    probe = FrameProbe(port) if port else None
    start, last_alive = time.time(), 0.0
    try:
        while job.poll() is None:
            family(root, known)
            frame_change = probe.last_change() if probe else 0.0
            if time.time() - max(start, frame_change, newest([log, *watch])) > stall:
                return "stuck"
            if servers_alive(known):
                last_alive = time.time()
            elif last_alive and time.time() - last_alive > 15:  # leave time for a normal shutdown
                return "server died"
            time.sleep(1)
        return "done" if job.returncode == 0 else "crashed"
    finally:
        kill([root, *known.values()])
        job.wait()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--log", type=Path, required=True)
    p.add_argument("--watch", type=Path, nargs="*", default=[], help="files whose changes also count as progress")
    p.add_argument("--port", type=int, default=0, help="port of the job's CARLA server; a new frame counts as progress")
    p.add_argument("--stall", type=float, default=300, help="seconds without progress before a restart")
    p.add_argument("--restarts", type=int, default=20)
    p.add_argument("command", nargs="+", help="put -- before the command")
    args = p.parse_args()
    for attempt in range(args.restarts + 1):
        result = run_once(args.command, args.log, args.watch, args.port, args.stall)
        now = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
        print(f"{now} run {attempt + 1}: {result}", flush=True)
        if result == "done":
            return
        time.sleep(5)
    sys.exit(f"gave up after {args.restarts} restarts")


if __name__ == "__main__":
    main()
