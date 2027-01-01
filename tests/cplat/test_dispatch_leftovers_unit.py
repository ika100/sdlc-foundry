"""#1899: test containers of ended runs and empty unit temp folders are removed; live ones stay."""
from __future__ import annotations

import os
import time
from pathlib import Path

import dispatch_isolation as di
import dispatch_leftovers as dl

NOW = 1_800_000_000.0
OLD = "2027-01-01T00:00:00.5Z"    # well over MAX_AGE before NOW (2027-01-15)
NEW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60))


def _docker(rows: list[tuple[str, str, str, str]], started: dict[str, str], calls: list[list[str]]):
    def run(args: list[str]) -> str | None:
        calls.append(args)
        if args[0] == "ps":
            return "\n".join("\t".join(r) for r in rows) + "\n"
        if args[0] == "inspect":
            return started.get(args[-1], "") + "\n"
        return ""
    return run


def _removed(calls: list[list[str]]) -> list[str]:
    return [c[-1] for c in calls if c[0] == "rm"]


def test_container_of_an_ended_run_is_removed() -> None:
    calls: list[list[str]] = []
    run = _docker([("c1", "s1", "", "running")], {"c1": OLD}, calls)
    assert dl.sweep_containers(run, NOW) == ["c1"]
    assert _removed(calls) == ["c1"]


def test_container_of_a_session_with_a_running_ryuk_stays() -> None:
    calls: list[list[str]] = []
    run = _docker([("c1", "s1", "", "running"), ("r1", "s1", "true", "running")], {"c1": OLD, "r1": OLD}, calls)
    assert dl.sweep_containers(run, NOW) == []
    assert _removed(calls) == []


def test_young_container_unlabeled_container_and_unreadable_age_stay() -> None:
    calls: list[list[str]] = []
    run = _docker([("c1", "s1", "", "running"), ("c2", "", "", "running"), ("c3", "s3", "", "running")],
                  {"c1": NEW, "c3": "garbage"}, calls)
    assert dl.sweep_containers(run, NOW) == []
    assert _removed(calls) == []


def test_a_container_that_never_started_stays() -> None:
    """docker prints the year 0001 for it: a live run may have created it a moment ago."""
    calls: list[list[str]] = []
    run = _docker([("c1", "s1", "", "created")], {"c1": "0001-01-01T00:00:00Z"}, calls)
    assert dl.sweep_containers(run, NOW) == []
    assert _removed(calls) == []


def test_docker_unavailable_removes_nothing() -> None:
    assert dl.sweep_containers(lambda args: None, NOW) == []


def test_a_ryuk_container_without_a_running_session_is_not_removed_by_the_container_rule() -> None:
    calls: list[list[str]] = []
    run = _docker([("r1", "s1", "true", "exited")], {"r1": OLD}, calls)
    assert dl.sweep_containers(run, NOW) == []


def test_only_empty_folders_of_no_worktree_and_old_enough_go(tmp_path: Path) -> None:
    names = {"empty": "cplat-aaaaaaaaaa", "kept": "cplat-bbbbbbbbbb", "full": "cplat-cccccccccc", "young": "cplat-dddddddddd"}
    for n in names.values():
        (tmp_path / n).mkdir()
    (tmp_path / names["full"] / "sock").write_text("x")
    (tmp_path / "cplat-suite-xyz").mkdir()
    (tmp_path / "other").mkdir()
    old = NOW - 2 * 3600
    for k in ("empty", "kept", "full"):
        os.utime(tmp_path / names[k], (old, old))
    os.utime(tmp_path / names["young"], (NOW - 60, NOW - 60))
    removed = dl.sweep_tmp({names["kept"]}, tmp_path, NOW)
    assert [p.name for p in removed] == [names["empty"]]
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [names["kept"], names["full"], names["young"], "cplat-suite-xyz", "other"])


def test_the_folder_of_an_existing_worktree_is_kept(tmp_path: Path, monkeypatch) -> None:
    wt = tmp_path / "wt"
    wt.mkdir()
    monkeypatch.setenv("CPLAT_UNIT_TMP_ROOT", str(tmp_path / "root"))
    folder = di.tmp_dir(wt)
    folder.mkdir(parents=True)
    os.utime(folder, (NOW - 7200, NOW - 7200))
    keep = dl._worktree_names(wt)
    assert dl.sweep_tmp(keep, folder.parent, NOW) == []
    assert dl.sweep_tmp(set(), folder.parent, NOW) == [folder]


def test_unit_tmp_root_moves_the_unit_folders(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CPLAT_UNIT_TMP_ROOT", str(tmp_path))
    assert di.tmp_dir(tmp_path / "wt").parent == tmp_path
    monkeypatch.delenv("CPLAT_UNIT_TMP_ROOT")
    assert di.tmp_dir(tmp_path / "wt").parent == Path("/tmp")


def test_sweep_runs_once_per_interval_and_never_raises(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("CPLAT_NO_LEFTOVER_SWEEP", raising=False)
    monkeypatch.setenv("CPLAT_UNIT_TMP_ROOT", str(tmp_path))
    monkeypatch.setattr(dl, "_last", 0.0)
    seen: list[int] = []
    monkeypatch.setattr(dl, "sweep_containers", lambda *a, **k: seen.append(1) or ["x"])
    monkeypatch.setattr(dl, "_worktree_names", lambda repo: set())
    assert dl.sweep(tmp_path, "o/r", NOW) == ["removed 1 test containers of ended runs"]
    assert dl.sweep(tmp_path, "o/r", NOW + 1) == []
    assert len(seen) == 1
    monkeypatch.setattr(dl, "sweep_containers", lambda *a, **k: 1 / 0)
    assert dl.sweep(tmp_path, "o/r", NOW + dl.INTERVAL + 5) == []


def test_sweep_is_off_in_the_test_suite(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CPLAT_NO_LEFTOVER_SWEEP", "1")
    monkeypatch.setattr(dl, "_last", 0.0)
    monkeypatch.setattr(dl, "sweep_containers", lambda *a, **k: 1 / 0)
    assert dl.sweep(tmp_path, "o/r", NOW) == []
