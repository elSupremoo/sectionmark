"""Stops an evaluation before it takes the memory the rest of the computer needs.

A local model can fill the graphics card. The desktop, a video call or a remote session on the
same card then fails first, and the driver may go down with it. So an evaluation does not start
with too little free memory, and a thread keeps reading while it runs.
"""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

GB = 1024**3


class LowMemory(Exception):
    """Says what is short, how much is left and what the limit is."""


def free_gpu() -> float | None:
    """GB free on the fullest NVIDIA card. None if this machine has none."""
    if not shutil.which("nvidia-smi"):
        return None
    command = ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)
        return min(int(line) for line in done.stdout.split()) / 1024
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise LowMemory("The graphics card does not say how much memory is free.") from e


class _WindowsMemory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
        (name, ctypes.c_uint64) for name in ("total", "free", "commit_total", "commit_free",
                                             "virtual_total", "virtual_free", "extended")]


def free_ram() -> float | None:
    """GB of main memory free. None where it cannot be read.

    Windows also has a limit on the memory it has promised to programs. It can run out while
    main memory looks free, so the smaller of the two counts.
    """
    if sys.platform == "win32":
        memory = _WindowsMemory(size=ctypes.sizeof(_WindowsMemory))
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            return None
        return min(memory.free, memory.commit_free) / GB
    try:
        lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
        [line] = [x for x in lines if x.startswith("MemAvailable:")]
        return int(line.split()[1]) * 1024 / GB
    except (OSError, ValueError):
        return None


def free_memory() -> dict[str, float]:
    """GB free of each kind of memory that this machine has and can tell about."""
    found = {"graphics": free_gpu(), "main": free_ram()}
    return {kind: free for kind, free in found.items() if free is not None}


class Headroom:
    def __init__(self, min_gpu: float = 4.0, min_ram: float = 3.0):
        self.limits = {"graphics": min_gpu, "main": min_ram}  # GB
        self.lowest: dict[str, float] = {}  # GB, over all readings so far

    def check(self) -> None:
        free = free_memory()
        for kind, value in free.items():
            self.lowest[kind] = round(min(value, self.lowest.get(kind, value)), 2)
        for kind, value in free.items():
            if value < self.limits[kind]:
                raise LowMemory(f"Only {value:.1f} GB of {kind} memory is free. The limit is "
                                f"{self.limits[kind]:g} GB.")

    @contextmanager
    def watch(self, stop: Callable[[str], None], every: float = 3.0) -> Iterator[None]:
        """Check now, then every few seconds in a thread until the block ends.

        The first check raises. Later ones call `stop` once, from the thread, because the main
        thread may be waiting for a model that no longer answers.
        """
        self.check()
        done = threading.Event()

        def loop() -> None:
            while not done.wait(every):
                try:
                    self.check()
                except LowMemory as e:
                    stop(str(e))
                    return

        thread = threading.Thread(target=loop, daemon=True, name="headroom")
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()
