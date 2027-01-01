"""Spec 270 (AC-270.11): the machine's 5-minute load and available memory against the policy's `host` limits.

  read(policy) -> HostLoad      one reading; `busy()` is the hold detail or None, `line()` the status line, `doc()` the JSON

On macOS the memory `fseventsd` holds is read too (#1899): above FSEVENTSD_LIMIT_GIB the host is busy, and the detail names the
command that fixes it (`sudo killall fseventsd`; cplat never runs it, it needs root). Other systems never read it.

`CPLAT_HOST_PROBE="<load5>,<free GiB>[,<fseventsd GiB>]"` (`?` for an unknown value) replaces the readings (a test seam).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

PROBE_ENV = "CPLAT_HOST_PROBE"
MEMINFO = Path("/proc/meminfo")
_GIB = 1024 ** 3
FSEVENTSD_LIMIT_GIB = 10
FSEVENTSD_FIX = "sudo killall fseventsd"
_UNITS = {"B": 1 / 1024 ** 3, "K": 1 / 1024 ** 2, "M": 1 / 1024, "G": 1.0, "T": 1024.0}


def cpus() -> int:
    return os.cpu_count() or 1


def load5() -> float:
    try:
        return float(os.getloadavg()[1])
    except (OSError, AttributeError):
        return 0.0


def _meminfo_gib(text: str) -> float | None:
    m = re.search(r"^MemAvailable:\s+(\d+)\s*kB", text, re.M)
    return int(m.group(1)) * 1024 / _GIB if m else None


def _vm_stat_gib(text: str) -> float | None:
    first = text.splitlines()[0] if text else ""
    size = re.search(r"page size of (\d+) bytes", first)
    if not size:
        return None
    pages = 0
    found = False
    for name in ("free", "inactive", "speculative"):
        m = re.search(rf"^Pages {name}:\s+(\d+)\.?\s*$", text, re.M)
        if m:
            pages += int(m.group(1))
            found = True
    return pages * int(size.group(1)) / _GIB if found else None


def free_gib() -> float | None:
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=10, check=True).stdout
            return _vm_stat_gib(out)
        return _meminfo_gib(MEMINFO.read_text())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _top_gib(text: str) -> float | None:
    """The MEM column of `top -l 1 -stats mem` (it counts compressed pages, which `ps` leaves out): `3072K`, `58G`, `1.5G+`."""
    for line in reversed(text.splitlines()):
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)([BKMGT])[+-]?\s*", line)
        if m:
            return float(m.group(1)) * _UNITS[m.group(2)]
    return None


def fseventsd_gib() -> float | None:
    """The memory `fseventsd` holds, in GiB; None off macOS, when the daemon is not found or `top` prints nothing readable."""
    if sys.platform != "darwin":
        return None
    try:
        pids = subprocess.run(["pgrep", "-x", "fseventsd"], capture_output=True, text=True, timeout=10).stdout.split()
        if not pids:
            return None
        out = subprocess.run(["top", "-l", "1", "-stats", "mem", "-pid", pids[0]], capture_output=True, text=True, timeout=30).stdout
        return _top_gib(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


@dataclass(frozen=True)
class HostLoad:
    load: float
    max_load: float
    free_gib: float | None
    min_free_gib: float
    fseventsd_gib: float | None = None

    def _numbers(self) -> str:
        free = "?" if self.free_gib is None else f"{self.free_gib:.1f}"
        return f"load {self.load:.1f} of {self.max_load:g}, {free} GiB free"

    def busy(self) -> str | None:
        if self.fseventsd_gib is not None and self.fseventsd_gib > FSEVENTSD_LIMIT_GIB:
            return f"fseventsd holds {self.fseventsd_gib:.1f} GiB, over {FSEVENTSD_LIMIT_GIB}; run: {FSEVENTSD_FIX}"
        low = self.free_gib is not None and self.min_free_gib > 0 and self.free_gib < self.min_free_gib
        return self._numbers() if self.load >= self.max_load or low else None

    def line(self) -> str:
        return f"host: {self._numbers()}"

    def doc(self) -> dict:
        doc = {"load": round(self.load, 1), "max_load": self.max_load,
               "free_gib": None if self.free_gib is None else round(self.free_gib, 1),
               "min_free_gib": self.min_free_gib, "busy": self.busy() is not None}
        if self.fseventsd_gib is not None:
            doc["fseventsd_gib"] = round(self.fseventsd_gib, 1)
        return doc


def _probe(raw: str) -> tuple[float, float | None, float | None]:
    load, free, fs = (raw.split(",") + ["", ""])[:3]

    def num(v: str) -> float | None:
        return None if v.strip() in ("", "?") else float(v)

    return float(load), num(free), num(fs)


def read(policy) -> HostLoad:
    host = policy.values.get("host") or {}
    raw = os.environ.get(PROBE_ENV)
    if raw:
        load, free, fs = _probe(raw)
    else:
        load, free, fs = load5(), free_gib(), fseventsd_gib()
    max_load = host.get("max_load")
    min_free = host.get("min_free_memory")
    return HostLoad(load=load, max_load=cpus() if max_load is None else max_load, free_gib=free,
                    min_free_gib=4 if min_free is None else min_free, fseventsd_gib=fs)
