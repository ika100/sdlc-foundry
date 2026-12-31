"""Spec 270 (AC-270.11): the machine's 5-minute load and available memory against the policy's `host` limits.

  read(policy) -> HostLoad      one reading; `busy()` is the hold detail or None, `line()` the status line, `doc()` the JSON

`CPLAT_HOST_PROBE="<load5>,<free GiB>"` (`?` for an unknown free memory) replaces both readings (a test seam).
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


@dataclass(frozen=True)
class HostLoad:
    load: float
    max_load: float
    free_gib: float | None
    min_free_gib: float

    def _numbers(self) -> str:
        free = "?" if self.free_gib is None else f"{self.free_gib:.1f}"
        return f"load {self.load:.1f} of {self.max_load:g}, {free} GiB free"

    def busy(self) -> str | None:
        low = self.free_gib is not None and self.min_free_gib > 0 and self.free_gib < self.min_free_gib
        return self._numbers() if self.load >= self.max_load or low else None

    def line(self) -> str:
        return f"host: {self._numbers()}"

    def doc(self) -> dict:
        return {"load": round(self.load, 1), "max_load": self.max_load,
                "free_gib": None if self.free_gib is None else round(self.free_gib, 1),
                "min_free_gib": self.min_free_gib, "busy": self.busy() is not None}


def _probe(raw: str) -> tuple[float, float | None]:
    load, _, free = raw.partition(",")
    free = free.strip()
    return float(load), (None if free in ("", "?") else float(free))


def read(policy) -> HostLoad:
    host = policy.values.get("host") or {}
    raw = os.environ.get(PROBE_ENV)
    if raw:
        load, free = _probe(raw)
    else:
        load, free = load5(), free_gib()
    max_load = host.get("max_load")
    min_free = host.get("min_free_memory")
    return HostLoad(load=load, max_load=cpus() if max_load is None else max_load, free_gib=free,
                    min_free_gib=4 if min_free is None else min_free)
