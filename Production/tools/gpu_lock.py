"""Share the single 4 GB GPU between Unity renders, music and voice generation.

Use as a context manager::

    from gpu_lock import gpu_lock
    with gpu_lock("music"):
        run_generation()

or wrap a command::

    python Production/tools/gpu_lock.py --owner unity -- <command> [args...]

The lock is the file ``Renders/Tools/gpu.lock``. It is created atomically and
removed when the job ends. A lock older than ``--stale-hours`` is treated as
left over from a crashed job and replaced.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "Renders" / "Tools" / "gpu.lock"


def _try_acquire(owner: str, stale_hours: float) -> bool:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    try:
        with LOCK.open("x", encoding="utf-8") as stream:
            json.dump({"owner": owner, "pid": os.getpid(), "started": time.time()}, stream)
        return True
    except FileExistsError:
        try:
            age_hours = (time.time() - LOCK.stat().st_mtime) / 3600
        except FileNotFoundError:
            return False
        if age_hours > stale_hours:
            with contextlib.suppress(FileNotFoundError):
                LOCK.unlink()
        return False


def refresh() -> None:
    """Long jobs call this now and then so their lock is never taken for a stale one."""
    with contextlib.suppress(FileNotFoundError):
        os.utime(LOCK)


@contextlib.contextmanager
def gpu_lock(owner: str, wait_seconds: float = 6 * 3600, stale_hours: float = 3.0, poll: float = 20.0):
    # Re-entrant for commands run by the CLI wrapper below: it passes its pid in GPU_LOCK_HELD.
    held = os.environ.get("GPU_LOCK_HELD")
    if held:
        try:
            if str(json.loads(LOCK.read_text(encoding="utf-8")).get("pid")) == held:
                yield
                return
        except (OSError, ValueError):
            pass
    deadline = time.monotonic() + wait_seconds
    announced = False
    while not _try_acquire(owner, stale_hours):
        if time.monotonic() > deadline:
            raise TimeoutError(f"GPU lock {LOCK} is still held after {wait_seconds:.0f}s")
        if not announced:
            holder = LOCK.read_text(encoding="utf-8", errors="replace") if LOCK.exists() else "?"
            print(f"[gpu_lock] waiting for GPU, held by {holder}", file=sys.stderr, flush=True)
            announced = True
        time.sleep(poll)
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            LOCK.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--wait-seconds", type=float, default=6 * 3600)
    parser.add_argument("--stale-hours", type=float, default=3.0)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("give a command after --")
    with gpu_lock(args.owner, args.wait_seconds, args.stale_hours, poll=2.0):
        env = dict(os.environ, GPU_LOCK_HELD=str(os.getpid()))
        return subprocess.run(command, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
