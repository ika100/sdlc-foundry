"""Spec 112: `--shard I/N` runs a deterministic round-robin slice of the suite; `--shard-report` records what a shard
collected and ran, so `scripts/check-shards.py` can prove the shards together are the whole suite.

Without `--shard` every hook does nothing. Test k (0-based, in node-id sort order) belongs to shard k % N + 1.

Spec 238: `--shard-plan PATH` drops the quarantined tests and splits the rest by recorded duration; `--quarantined` runs only the
quarantined tests (shard 0 of the report). Without `--shard-plan` the split is the round-robin above.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import pytest

_CPLAT = str(Path(__file__).resolve().parents[2] / "scripts" / "cplat")
if _CPLAT not in sys.path:
    sys.path.append(_CPLAT)

import citests  # noqa: E402  (spec 238: stdlib-only core, found through the path line above)

_STATE = pytest.StashKey[dict]()


def _parse(value: str) -> tuple[int, int]:
    err = pytest.UsageError(f"--shard must be I/N with 1 <= I <= N, got {value}")
    parts = value.split("/")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise err
    i, n = int(parts[0]), int(parts[1])
    if not 1 <= i <= n:
        raise err
    return i, n


def _state(config):
    return config.stash.get(_STATE, None)


def _is_worker(config) -> bool:
    return hasattr(config, "workerinput")


def pytest_addoption(parser):
    group = parser.getgroup("sharding")
    group.addoption("--shard", action="store", default=None, metavar="I/N",
                    help="run only shard I of N (round-robin over the sorted node ids)")
    group.addoption("--shard-report", action="store", default=None, metavar="PATH",
                    help="write what this shard collected and ran as JSON (needs --shard or --quarantined)")
    group.addoption("--shard-plan", action="store", default=None, metavar="PATH",
                    help="shard-plan.json: durations for the split and the quarantined tests (spec 238)")
    group.addoption("--quarantined", action="store_true", default=False,
                    help="run only the quarantined tests of --shard-plan, reported as shard 0 (needs --shard-plan, --shard-report)")


def pytest_configure(config):
    value = config.getoption("--shard")
    report = config.getoption("--shard-report")
    plan_path = config.getoption("--shard-plan")
    quarantined = config.getoption("--quarantined")
    if quarantined and (plan_path is None or report is None):
        raise pytest.UsageError("--quarantined needs --shard-plan and --shard-report")
    if value is None and not quarantined:
        if report is not None:
            raise pytest.UsageError("--shard-report needs --shard")
        return
    index, total = (0, 4) if quarantined else _parse(value)
    plan = citests.load_plan(plan_path) if plan_path is not None else None
    path = None
    if report is not None:
        path = Path(report)
        if not path.is_absolute():
            path = Path(config.invocation_params.dir) / path
    config.stash[_STATE] = {"index": index, "total": total, "path": path, "collected": None, "kept": None,
                            "ran": set(), "worker_lists": [], "bad": False, "start": None, "seconds": {},
                            "plan": plan, "only_quarantined": quarantined, "split": "round-robin", "estimate": None,
                            "notes": [], "failed": {}, "worker_meta": []}


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(session, config, items):
    st = _state(config)
    if st is None:
        return
    ordered = sorted(items, key=lambda it: it.nodeid)
    st["collected"] = [it.nodeid for it in ordered]
    plan = st["plan"]
    quarantine = (plan.quarantine if plan else None) or {}
    held = {i for i in st["collected"] if citests.signature(i) in quarantine}
    if st["only_quarantined"]:
        keep = held
    else:
        shards, estimates = citests.split([i for i in st["collected"] if i not in held],
                                          plan.durations if plan else None, st["total"])
        keep = set(shards[st["index"] - 1])
        if estimates is not None:
            st["split"], st["estimate"] = "duration", estimates[st["index"] - 1]
    st["notes"] = list(plan.notes) if plan else []
    kept = [it for it in items if it.nodeid in keep]
    dropped = [it for it in items if it.nodeid not in keep]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = kept
    st["kept"] = len(kept)


def pytest_report_collectionfinish(config):
    st = _state(config)
    if st is None or st["kept"] is None:
        return None
    return f"shard {st['index']}/{st['total']}: {st['kept']} of {len(st['collected'])} tests"


def _failure_text(report) -> str:
    """The longrepr, without the closing `path:line: Exc` location line, so the last lines are the failure message itself."""
    lines = str(report.longrepr).rstrip().splitlines()
    if len(lines) > 1 and re.match(r"^\S+:\d+: ", lines[-1]):
        lines.pop()
    return "\n".join(lines)


def pytest_runtest_logreport(report):
    # Called in the controller / serial process through the config of the session; workers also see it, ignore there.
    config = _CONFIG.get("config")
    if config is None or _is_worker(config):
        return
    st = _state(config)
    if st is not None:
        st["ran"].add(report.nodeid)
        if report.failed and report.nodeid not in st["failed"]:
            st["failed"][report.nodeid] = citests.tail(_failure_text(report))
        st["seconds"][report.nodeid] = st["seconds"].get(report.nodeid, 0.0) + report.duration


_CONFIG: dict = {}


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    _CONFIG["config"] = session.config
    st = _state(session.config)
    if st is not None:
        st["start"] = time.monotonic()


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error):
    config = node.config
    st = _state(config)
    out = getattr(node, "workeroutput", None) or {}
    if st is not None and "shard_collected" in out:
        st["worker_lists"].append(out["shard_collected"])
        st["worker_meta"].append((out.get("shard_split"), out.get("shard_estimate"), out.get("shard_notes")))


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    config = session.config
    st = _state(config)
    if st is None:
        return
    if st["plan"] is not None and not st["kept"] and session.exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = pytest.ExitCode.OK         # spec 238: a shard the quarantine left empty is a green shard
    if _is_worker(config):
        config.workeroutput["shard_collected"] = st["collected"]
        config.workeroutput["shard_estimate"] = st["estimate"]
        config.workeroutput["shard_split"] = st["split"]
        config.workeroutput["shard_notes"] = st["notes"]
        return
    collected = st["collected"]
    if st["worker_lists"]:
        first = st["worker_lists"][0]
        if any(lst != first for lst in st["worker_lists"]):
            collected = None
            st["bad"] = True
            if session.exitstatus == 0:
                session.exitstatus = 1
        else:
            collected = first
            if st["worker_meta"][0][0] is not None:
                st["split"], st["estimate"], st["notes"] = st["worker_meta"][0]
    if st["path"] is not None:
        data = {"shard": st["index"], "total": st["total"], "collected": collected, "ran": sorted(st["ran"])}
        if st["start"] is not None:
            slowest = sorted(((round(v, 2), k) for k, v in st["seconds"].items()), key=lambda t: (-t[0], t[1]))[:15]
            data["wall_s"] = round(time.monotonic() - st["start"], 2)
            data["slowest"] = [{"id": k, "s": v} for v, k in slowest]
        quarantine = (st["plan"].quarantine if st["plan"] else None) or {}
        held = sorted(i for i in collected or [] if citests.signature(i) in quarantine)
        root = os.path.relpath(config.rootpath, config.invocation_params.dir)
        data["root"] = "" if root == "." else Path(root).as_posix()      # spec 238: test ids are relative to pytest's root folder
        measured = round(sum(round(v, 2) for v in st["seconds"].values()), 2)     # only this shard's tests ran
        data.update({"split": st["split"], "estimate_s": st["estimate"], "measured_s": measured, "notes": st["notes"], "quarantined": held,
                     "quarantine_issues": {i: quarantine[citests.signature(i)] for i in held}, "failed": st["failed"],
                     "durations": {k: round(v, 3) for k, v in sorted(st["seconds"].items())}})
        st["path"].parent.mkdir(parents=True, exist_ok=True)
        st["path"].write_text(json.dumps(data), encoding="utf-8")
