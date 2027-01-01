"""Unit tests for `host_load` and the `host` policy keys (spec 270, t10, AC-270.11)."""
import pytest

import dispatch_policy
import host_load
from core import PlatformError
from host_load import HostLoad


def _load(tmp_path, text):
    (tmp_path / ".platform").mkdir(exist_ok=True)
    (tmp_path / ".platform" / "dispatch.yml").write_text(text)
    return dispatch_policy.load(tmp_path)


def test_policy_defaults_are_listed_as_defaulted(tmp_path):
    pol = _load(tmp_path, "slots: 2\n")
    assert pol.values["host"] == {"max_load": None, "min_free_memory": 4}
    assert "host.max_load" in pol.defaulted and "host.min_free_memory" in pol.defaulted


def test_a_valid_host_mapping_is_kept(tmp_path):
    pol = _load(tmp_path, "host:\n  max_load: 9.5\n  min_free_memory: 0\n")
    assert pol.values["host"] == {"max_load": 9.5, "min_free_memory": 0}
    assert "host.max_load" not in pol.defaulted and "host.min_free_memory" not in pol.defaulted


def test_a_null_max_load_counts_as_defaulted(tmp_path):
    pol = _load(tmp_path, "host:\n  max_load: null\n")
    assert pol.values["host"]["max_load"] is None and "host.max_load" in pol.defaulted


@pytest.mark.parametrize("text,message", [
    ("max_load: 0", "host.max_load: 0 is not allowed (allowed: a number > 0 or null)"),
    ("max_load: true", "host.max_load: True is not allowed"),
    ("min_free_memory: -1", "host.min_free_memory: -1 is not allowed (allowed: a number >= 0 (GiB))"),
    ("min_free_memory: false", "host.min_free_memory"),
    ("cores: 4", "host.cores: unknown key (allowed: max_load, min_free_memory)"),
])
def test_a_bad_host_mapping_fails(tmp_path, text, message):
    with pytest.raises(PlatformError) as e:
        _load(tmp_path, f"host:\n  {text}\n")
    assert message in str(e.value)


def _hl(load=3.0, max_load=12, free=18.0, floor=4):
    return HostLoad(load=load, max_load=max_load, free_gib=free, min_free_gib=floor)


def test_busy_by_load_below_at_and_above_the_limit():
    assert _hl(load=11.9).busy() is None
    assert _hl(load=12.0).busy() == "load 12.0 of 12, 18.0 GiB free"
    assert _hl(load=14.2, free=3.1).busy() == "load 14.2 of 12, 3.1 GiB free"


def test_busy_by_memory_below_the_floor():
    assert _hl(free=3.9).busy() == "load 3.0 of 12, 3.9 GiB free"
    assert _hl(free=4.0).busy() is None


def test_a_zero_memory_floor_turns_the_check_off():
    assert _hl(free=0.1, floor=0).busy() is None


def test_unknown_memory_is_never_busy():
    assert _hl(free=None).busy() is None


def test_line_and_doc():
    h = _hl(load=3.24, max_load=9.5, free=18.44, floor=2)
    assert h.line() == "host: load 3.2 of 9.5, 18.4 GiB free"
    assert h.doc() == {"load": 3.2, "max_load": 9.5, "free_gib": 18.4, "min_free_gib": 2, "busy": False}
    assert _hl(free=None).line() == "host: load 3.0 of 12, ? GiB free"
    assert _hl(free=None).doc()["free_gib"] is None


def _policy(tmp_path, text="slots: 2\n"):
    return _load(tmp_path, text)


def test_a_null_max_load_uses_the_cpu_count(tmp_path, monkeypatch):
    monkeypatch.delenv(host_load.PROBE_ENV, raising=False)
    monkeypatch.setattr(host_load, "cpus", lambda: 8)
    monkeypatch.setattr(host_load, "load5", lambda: 1.0)
    monkeypatch.setattr(host_load, "free_gib", lambda: 10.0)
    h = host_load.read(_policy(tmp_path))
    assert (h.load, h.max_load, h.free_gib, h.min_free_gib) == (1.0, 8, 10.0, 4)


def test_the_policy_limits_are_used(tmp_path, monkeypatch):
    monkeypatch.delenv(host_load.PROBE_ENV, raising=False)
    monkeypatch.setattr(host_load, "load5", lambda: 1.0)
    monkeypatch.setattr(host_load, "free_gib", lambda: 10.0)
    h = host_load.read(_policy(tmp_path, "host:\n  max_load: 6\n  min_free_memory: 2\n"))
    assert (h.max_load, h.min_free_gib) == (6, 2)


def test_the_probe_env_replaces_both_readings(tmp_path, monkeypatch):
    monkeypatch.setenv(host_load.PROBE_ENV, "14.2,3.1")
    monkeypatch.setattr(host_load, "load5", lambda: pytest.fail("read"))
    monkeypatch.setattr(host_load, "free_gib", lambda: pytest.fail("read"))
    h = host_load.read(_policy(tmp_path, "host:\n  max_load: 12\n"))
    assert (h.load, h.free_gib) == (14.2, 3.1)
    assert h.busy() == "load 14.2 of 12, 3.1 GiB free"


def test_the_probe_env_accepts_an_unknown_memory(tmp_path, monkeypatch):
    monkeypatch.setenv(host_load.PROBE_ENV, "3.2,?")
    h = host_load.read(_policy(tmp_path))
    assert h.load == 3.2 and h.free_gib is None


VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               65536.
Pages active:                            300000.
Pages inactive:                           32768.
Pages speculative:                        16384.
"""


def test_vm_stat_is_parsed(monkeypatch):
    class R:
        stdout = VM_STAT

    monkeypatch.setattr(host_load.sys, "platform", "darwin")
    monkeypatch.setattr(host_load.subprocess, "run", lambda *a, **k: R())
    assert host_load.free_gib() == pytest.approx((65536 + 32768 + 16384) * 16384 / 1024 ** 3)


def test_proc_meminfo_is_parsed(tmp_path, monkeypatch):
    f = tmp_path / "meminfo"
    f.write_text("MemTotal:       32000000 kB\nMemFree:  100 kB\nMemAvailable:    8388608 kB\n")
    monkeypatch.setattr(host_load.sys, "platform", "linux")
    monkeypatch.setattr(host_load, "MEMINFO", f)
    assert host_load.free_gib() == pytest.approx(8.0)


def test_fseventsd_over_the_limit_holds_a_start_and_names_the_fix():
    """#1899: above 10 GiB the host is busy, whatever load and memory say, and the detail carries the command to run."""
    h = HostLoad(load=1.0, max_load=12, free_gib=18.0, min_free_gib=4, fseventsd_gib=58.0)
    assert h.busy() == "fseventsd holds 58.0 GiB, over 10; run: sudo killall fseventsd"
    assert h.doc()["busy"] is True and h.doc()["fseventsd_gib"] == 58.0


def test_fseventsd_at_or_below_the_limit_or_unknown_is_not_busy():
    ok = dict(load=1.0, max_load=12, free_gib=18.0, min_free_gib=4)
    assert HostLoad(**ok, fseventsd_gib=10.0).busy() is None
    assert HostLoad(**ok, fseventsd_gib=None).busy() is None
    assert "fseventsd_gib" not in HostLoad(**ok).doc()


def test_the_probe_env_takes_a_third_value_for_fseventsd(tmp_path, monkeypatch):
    monkeypatch.setenv(host_load.PROBE_ENV, "1.0,18,42.5")
    h = host_load.read(_policy(tmp_path))
    assert h.fseventsd_gib == 42.5 and h.busy().endswith("run: sudo killall fseventsd")
    monkeypatch.setenv(host_load.PROBE_ENV, "1.0,18,?")
    assert host_load.read(_policy(tmp_path)).fseventsd_gib is None


@pytest.mark.parametrize("text,gib", [("3072K\n", 3 / 1024), ("MEM\n58G\n", 58.0), ("1.5G+\n", 1.5), ("512M-\n", 0.5), ("nothing\n", None), ("", None)])
def test_top_output_is_parsed(text, gib):
    assert host_load._top_gib(text) == (pytest.approx(gib) if gib is not None else None)


def test_fseventsd_is_never_read_off_macos(monkeypatch):
    monkeypatch.setattr(host_load.sys, "platform", "linux")
    monkeypatch.setattr(host_load.subprocess, "run", lambda *a, **k: pytest.fail("run"))
    assert host_load.fseventsd_gib() is None


def test_fseventsd_is_read_with_pgrep_and_top(monkeypatch):
    calls = []

    class R:
        def __init__(self, out):
            self.stdout = out

    def run(cmd, **kw):
        calls.append(cmd[0])
        return R("4242\n" if cmd[0] == "pgrep" else "MEM\n58G\n")

    monkeypatch.setattr(host_load.sys, "platform", "darwin")
    monkeypatch.setattr(host_load.subprocess, "run", run)
    assert host_load.fseventsd_gib() == 58.0 and calls == ["pgrep", "top"]


def test_an_unreadable_source_gives_none(tmp_path, monkeypatch):
    monkeypatch.setattr(host_load.sys, "platform", "linux")
    monkeypatch.setattr(host_load, "MEMINFO", tmp_path / "missing")
    assert host_load.free_gib() is None
    f = tmp_path / "meminfo"
    f.write_text("nothing useful\n")
    monkeypatch.setattr(host_load, "MEMINFO", f)
    assert host_load.free_gib() is None
