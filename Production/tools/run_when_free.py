"""Run one heavy command (a Unity render or import) when the computer has room for it, and never crowd out other programs.

    python Production/tools/run_when_free.py --hours 24 -- "D:/Unity/.../Unity.exe" -batchmode -quit ...

1. Waits for free memory, page file room and space on C: WITHOUT holding the shared GPU lock.
2. Takes the lock and starts the command at low priority.
3. Memory short: pauses the command and goes on when there is room again.
   Page file nearly full for 10 seconds: closes it. Windows would grow the page file next, in one jump of about 7 GB,
   which nearly fills C: and hurts every program on the computer. A paused command would keep the space.
   With --grow 7.5 that jump is allowed while C: has space for it. Off by default: this work must not use C:.
   C: short all the same: closes it at once.
   After closing, or after a pause of more than 10 minutes, it returns to 1. Gives up after --tries such stops.

It only ever pauses or closes the command it started itself. A command that is closed starts again from the beginning,
so it should skip finished work (RoughCutBuild: -roughResume yes). Frames cut off in the middle are removed from
--frames folders. Exit: the command's own code, 3 = never enough room, 4 = closed too often.
"""
import argparse, ctypes, os, shutil, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gpu_lock import gpu_lock  # noqa: E402

GB = 2 ** 30
TEMPORARY = Path("D:/Tools/tmp/vikram-betal/temp")
kernel, nt = ctypes.windll.kernel32, ctypes.windll.ntdll


class MemoryStatus(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (name, ctypes.c_ulonglong) for name in "total free page_total page_free virtual_total virtual_free extended".split()]


class ProcessMemory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
        (name, ctypes.c_size_t) for name in "peak_set set a b c d private peak_private e".split()]


def room():
    """Free memory, free page file room and free space on C:, in GB."""
    status = MemoryStatus()
    status.size = ctypes.sizeof(status)
    kernel.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.free / GB, status.page_free / GB, shutil.disk_usage("C:/").free / GB


def can_grow(now, limits):
    """True when the page file may grow (--grow) and C: can take the jump and still stay above --stop-disk."""
    return limits.grow > 0 and now[2] >= limits.grow + limits.stop_disk + 0.5


def used(child):
    memory = ProcessMemory()
    memory.size = ctypes.sizeof(memory)
    kernel.K32GetProcessMemoryInfo(ctypes.c_void_p(int(child._handle)), ctypes.byref(memory), memory.size)
    return memory.set / GB, memory.private / GB


def pause(child):
    nt.NtSuspendProcess(ctypes.c_void_p(int(child._handle)))
    kernel.K32EmptyWorkingSet(ctypes.c_void_p(int(child._handle)))


def go_on(child):
    nt.NtResumeProcess(ctypes.c_void_p(int(child._handle)))


def surroundings():
    """The command's temporary files go to D:, not to the small drive C:."""
    return dict(os.environ, TEMP=str(TEMPORARY), TMP=str(TEMPORARY)) if TEMPORARY.is_dir() else None


def say(text):
    print(time.strftime("%H:%M:%S"), text, flush=True)


def drop_unfinished(folders):
    """A PNG cut off in the middle has no IEND at its end; look at the newest few of each folder."""
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        images = [entry for entry in os.scandir(folder) if entry.name.endswith(".png")]
        for entry in sorted(images, key=lambda image: image.stat().st_mtime)[-6:]:
            with open(entry.path, "rb") as stream:
                stream.seek(max(0, entry.stat().st_size - 12))
                whole = b"IEND" in stream.read()
            if not whole:
                os.remove(entry.path)
                say(f"removed half-written {entry.name}")


def run(command, limits):
    """Returns (exit code, closed by us)."""
    child = subprocess.Popen(command, env=surroundings(), creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    begun = said = time.time()
    lowest, most, tight, full, roomy, pauses, since, closed = [99.0] * 3, 0.0, 0, 0, 0, 0, None, ""
    try:
        while child.poll() is None:
            now, (in_memory, in_all) = room(), used(child)
            lowest, most = [min(a, b) for a, b in zip(lowest, now)], max(most, in_all)
            text = f"free {now[0]:.1f} GB, page file room {now[1]:.1f} GB, C: {now[2]:.1f} GB, mine {in_memory:.1f} / {in_all:.1f} GB"
            if time.time() - said > 120:
                say(text)
                said = time.time()
            full = full + 1 if now[1] < limits.stop_page and not can_grow(now, limits) else 0
            if now[2] < limits.stop_disk:
                closed = "C: short"
            elif full >= 3:
                closed = "page file nearly full"
            elif since is None:
                tight = tight + 1 if now[0] < limits.stop else 0
                if tight >= 6 or now[0] < limits.stop / 3:
                    pause(child)
                    since, roomy, pauses = time.time(), 0, pauses + 1
                    say("paused: " + text)
            else:
                roomy = roomy + 1 if now[0] >= limits.stop + 1.1 else 0
                if roomy >= 4:
                    go_on(child)
                    since, tight = None, 0
                    say("went on: " + text)
                elif time.time() - since > 600:
                    closed = "paused for 10 minutes"
            if closed:
                say(f"closing my own command ({closed}): {text}")
                break
            time.sleep(5)
    finally:
        # Also when this script is interrupted: never leave a paused command behind.
        if child.poll() is None:
            subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True)
            child.wait()
    say(f"ended after {(time.time() - begun) / 60:.1f} min, exit {child.returncode}, paused {pauses} times; lowest free "
        f"{lowest[0]:.1f} GB, page file room {lowest[1]:.1f} GB, C: {lowest[2]:.1f} GB; mine at most {most:.1f} GB")
    return child.returncode, bool(closed)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", type=float, default=3.2, help="GB of free memory needed to start")
    parser.add_argument("--start-page", type=float, default=7.5,
                        help="GB of page file room needed to start: about 3 for a light scene, the rest for what other programs "
                             "may take within seconds; 9 for a crowded scene")
    parser.add_argument("--start-disk", type=float, default=7.0, help="GB free on C: needed to start")
    parser.add_argument("--stop", type=float, default=0.9, help="pause below this much free memory")
    parser.add_argument("--stop-page", type=float, default=2.0, help="close below this much page file room for 10 seconds")
    parser.add_argument("--stop-disk", type=float, default=4.5, help="close below this much space on C:")
    parser.add_argument("--grow", type=float, default=0,
                        help="7.5 = let Windows enlarge the page file on C: by one jump of that many GB; 0 = never count on it")
    parser.add_argument("--hours", type=float, default=8)
    parser.add_argument("--tries", type=int, default=6)
    parser.add_argument("--owner", default="unity")
    parser.add_argument("--frames", nargs="*", default=[], help="frame folders to clean of half-written images")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    command = options.command[1:] if options.command[:1] == ["--"] else options.command
    if not command:
        parser.error("give a command after --")

    def enough():
        free, page, disk = now = room()
        page += options.grow if can_grow(now, options) else 0
        return free >= options.start and page >= options.start_page and disk >= options.start_disk

    deadline, stops, told = time.time() + 3600 * options.hours, 0, 0.0
    while True:
        good = 0
        while good < 4:
            good = good + 1 if enough() else 0
            now = "free %.1f GB, page file room %.1f GB, C: %.1f GB" % room()
            if time.time() > deadline:
                say("gave up: " + now)
                return 3
            if not good and time.time() - told > 1800:
                say(f"waiting: {now} (needs {options.start} / {options.start_page} / {options.start_disk})")
                told = time.time()
            if good < 4:
                time.sleep(10)
        with gpu_lock(options.owner):
            if not enough():
                continue
            say("start: free %.1f GB, page file room %.1f GB, C: %.1f GB" % room())
            code, closed = run(command, options)
        drop_unfinished(options.frames)
        if not closed:
            return code
        stops += 1
        if stops >= options.tries:
            say(f"gave up after {stops} stops")
            return 4
        time.sleep(120)


if __name__ == "__main__":
    raise SystemExit(main())
