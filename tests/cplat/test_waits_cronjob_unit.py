"""Unit tests for spec 258 t3: effective_health and cronjob_images edge cases."""
import subprocess

import envwait
import ship


def res(kind, group, health=None):
    r = {"kind": kind, "group": group, "name": "n", "namespace": "ns"}
    return {**r, "health": {"status": health}} if health else r


def test_unknown_health_ranks_between_progressing_and_healthy():
    st = {"health": {"status": "Degraded"}, "resources": [res("CronJob", "batch", "Degraded"), res("A", "", "Healthy"), res("B", "", "Suspended")]}
    assert envwait.effective_health(st) == "Suspended"


def test_no_resources_keeps_own_health():
    assert envwait.effective_health({"health": {"status": "Progressing"}}) == "Progressing"


def test_cronjob_images_skips_failed_reads_and_duplicates(monkeypatch):
    out = iter([subprocess.CompletedProcess([], 1, "", "x"), subprocess.CompletedProcess([], 0, "a:1", ""),
                subprocess.CompletedProcess([], 0, "a:1", "")])
    monkeypatch.setattr(ship, "run", lambda cmd, **kw: next(out))
    st = {"resources": [res("CronJob", "batch"), res("CronJob", "batch"), res("CronJob", "batch")]}
    assert ship.cronjob_images("c", st) == ["a:1"]
