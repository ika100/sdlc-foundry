"""Spec 268: a run of the cplat tests seeds its uv cache from the test wheel cache W only when a test starts uv.

Like the spec 208 tests, the `runtemp` plugin runs in a nested pytest (`-p runtemp`) on a scratch suite inside the 208 `Sandbox`.
The scratch tests start uv by name through PATH (the contract: the plugin's `uv` shim is first on PATH). The unit suite proves the
cause deterministically; AC-268.5 to .7 are wall-clock measurements recorded in the pull request (A1), and the tests tagged with
them below hold the deterministic part of the cause.
"""
import hashlib
import os
import re
import shutil
import subprocess

import pytest

from runtemp_support import Sandbox, snapshot, state_of
from waiting import wait_for

needs_uv = pytest.mark.skipif(not shutil.which("uv"), reason="the test starts a real uv")

HELPERS = '''
import json, os, subprocess, sys, time

CACHE = os.environ["UV_CACHE_DIR"]
MARK = os.path.join(CACHE, ".cplat-runtemp", "seeded")
BUCKETS = ("archive-v", "wheels-v")   # uv itself writes sdists-v*/.git and .gitignore into any cache it starts on
SCRIPT = "# /// script\\n# requires-python = \\">=3.8\\"\\n# dependencies = []\\n# ///\\nprint('hello-268')\\n"


def files(cache=CACHE):
    out = []
    for b in sorted(os.listdir(cache)) if os.path.isdir(cache) else []:
        if b.startswith(BUCKETS):
            for root, _, names in os.walk(os.path.join(cache, b)):
                out += [os.path.relpath(os.path.join(root, n), cache) for n in names]
    return sorted(out)


def w_nlinks():
    w = os.path.join(os.environ["XDG_CACHE_HOME"], "sdlc-foundry", "test-wheels")
    return sorted(os.stat(os.path.join(r, n)).st_nlink for r, _, names in os.walk(w) for n in names)


def record(kind, **kw):
    kw.update(kind=kind, worker=os.environ.get("PYTEST_XDIST_WORKER", "main"), marker=os.path.exists(MARK),
              marker_mtime=os.stat(MARK).st_mtime_ns if os.path.exists(MARK) else None, files=files(),
              top=sorted(n for n in os.listdir(CACHE) if n != ".cplat-runtemp") if os.path.isdir(CACHE) else [])
    with open(os.environ["SCRATCH_OUT"], "a") as f:
        f.write(json.dumps(kw) + "\\n")


def run_uv(tmp_path, *args):
    """uv by name through PATH, offline, on an inline script without dependencies."""
    script = tmp_path / "s.py"
    script.write_text(SCRIPT)
    env = dict(os.environ, UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never")
    return subprocess.run(["uv", "run", "--no-project", "--python", sys.executable, *args, str(script)], env=env,
                          capture_output=True, text=True, timeout=100)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
'''

PLAIN = HELPERS + '''

def test_a_1(tmp_path):
    (tmp_path / "f").write_text("x")
    record("plain", nlinks=w_nlinks())


def test_a_2(tmp_path):
    (tmp_path / "f").write_text("x")
    record("plain", nlinks=w_nlinks())
'''

UV_TESTS = HELPERS + '''

def test_a_1(tmp_path):
    record("plain")


def test_a_2(tmp_path):
    record("plain")


def test_uv(tmp_path):
    p = run_uv(tmp_path)
    record("uv", rc=p.returncode, out=p.stdout, err=p.stderr[-500:])
'''

CONCURRENT = HELPERS + '''

def both_ready(name, other):
    barrier = os.environ["SCRATCH_BARRIER"]
    write(os.path.join(barrier, name), "")
    deadline = time.time() + 30
    while not os.path.exists(os.path.join(barrier, other)) and time.time() < deadline:
        time.sleep(0.02)   # fake-delay: the scratch run's barrier poll, no waiting helper in a nested suite


def test_uv_a(tmp_path):
    both_ready("a", "b")
    p = run_uv(tmp_path)
    record("uv", rc=p.returncode, out=p.stdout, err=p.stderr[-500:])


def test_uv_b(tmp_path):
    both_ready("b", "a")
    p = run_uv(tmp_path)
    record("uv", rc=p.returncode, out=p.stdout, err=p.stderr[-500:])
'''

FLOW = HELPERS + '''

def test_uv_and_a_new_wheel(tmp_path):
    ident = os.environ["SCRATCH_IDS"]
    if os.environ.get("SCRATCH_UV"):
        p = run_uv(tmp_path)
        record("uv", rc=p.returncode, out=p.stdout, err=p.stderr[-500:])
    write(f"{CACHE}/archive-v0/{ident}/lib.py", "x" * 100)   # what a nested uv downloads
    write(f"{CACHE}/wheels-v5/pypi/pkg-{ident}/1.0-py3.msgpack", ident)
'''

ENDS = HELPERS + '''

def test_ends(tmp_path):
    (tmp_path / "marker.txt").write_text("kept?")
    if os.environ.get("SCRATCH_UV"):
        p = run_uv(tmp_path)
        assert p.returncode == 0, p.stderr
    if os.environ.get("SCRATCH_FAIL"):
        assert False, "scratch failure"
'''


@pytest.fixture
def sb(tmp_path):
    return Sandbox(tmp_path)


def put_w(sb, ident, *, size=100):
    """An entry in W as uv lays it out: an archive and the pointer that names it."""
    a = sb.W / "archive-v0" / ident
    a.mkdir(parents=True)
    (a / "lib.py").write_text("x" * size)
    ptr = sb.W / "wheels-v5" / "pypi" / f"pkg-{ident}"
    ptr.mkdir(parents=True, exist_ok=True)
    (ptr / "1.0-py3.msgpack").write_text(ident)


def entry_files(ident):
    return [f"archive-v0/{ident}/lib.py", f"wheels-v5/pypi/pkg-{ident}/1.0-py3.msgpack"]


def w_files(sb):
    """The wheels and archives of W (a real uv also leaves its `sdists-v*/.git` marker files there, which are no wheel)."""
    names = (p.relative_to(sb.W).as_posix() for p in sb.W.rglob("*") if p.is_file()) if sb.W.exists() else ()
    return sorted(n for n in names if n.startswith(("archive-v", "wheels-v")))


def w_state(sb):
    """Every file of W with its inode and link count, so a hard link made to it shows."""
    return {p.relative_to(sb.W).as_posix(): (p.stat().st_ino, p.stat().st_nlink) for p in sb.W.rglob("*") if p.is_file()}


def kind(sb, name):
    return [r for r in sb.records() if r["kind"] == name]


WORKERS = [pytest.param([], id="serial"), pytest.param(["-n", "2"], id="xdist")]


# ---------------- AC-268.1: a run that starts no uv does not seed ----------------

@pytest.mark.parametrize("extra", [[], ["-n", "2"], ["--basetemp", "BASETEMP"]], ids=["serial", "xdist", "basetemp"])
def test_a_run_without_uv_links_nothing_from_the_wheel_cache_ac_268_1(sb, extra):  # AC-268.1
    for ident in ("aaa", "bbb", "ccc"):
        put_w(sb, ident)
    before = w_state(sb)
    snap = snapshot(sb.W)
    extra = [str(sb.base / "bt") if a == "BASETEMP" else a for a in extra]
    p = sb.run(PLAIN, *extra)
    assert p.returncode == 0, p.stdout + p.stderr
    got = kind(sb, "plain")
    assert len(got) == 2
    for r in got:
        assert r["files"] == [], "the run's cache holds no link to or copy of a file of W"
        assert r["top"] == [], r["top"]
        assert r["marker"] is False, "`.cplat-runtemp/seeded` is absent: nothing seeded"
        assert r["nlinks"] == [1] * 6, "no file of W has a second link"
    assert w_state(sb) == before and snapshot(sb.W) == snap, "W has the same entries, inodes and link counts"


# ---------------- AC-268.2: a test that starts uv finds the warm cache, however the suite starts ----------------

SCENARIOS = [
    pytest.param(["test_scratch.py::test_uv"], id="alone"),
    pytest.param(["test_scratch.py"], id="file"),
    pytest.param(["-k", "test_a_1 or test_a_2 or test_uv"], id="after-non-uv-tests"),
    pytest.param([], id="full"),
]


@needs_uv
@pytest.mark.parametrize("workers", [[], ["-n", "auto"]], ids=["serial", "auto"])
@pytest.mark.parametrize("args", SCENARIOS)
def test_a_nested_uv_run_offline_finds_the_warm_cache_ac_268_2(sb, args, workers):  # AC-268.2
    put_w(sb, "aaa")
    put_w(sb, "bbb")
    p = sb.run(UV_TESTS, *workers, *args)
    assert p.returncode == 0, p.stdout + p.stderr
    [r] = kind(sb, "uv")
    assert r["rc"] == 0 and "hello-268" in r["out"], r
    assert r["files"] == sorted(entry_files("aaa") + entry_files("bbb")), "the first uv start seeded W's entries into the run's cache"
    assert r["marker"] is True, "`.cplat-runtemp/seeded` exists once uv started"


@needs_uv
def test_two_workers_starting_uv_at_the_same_time_both_succeed_ac_268_2(sb, tmp_path):  # AC-268.2
    barrier = tmp_path / "barrier"
    barrier.mkdir()
    put_w(sb, "aaa")
    p = sb.run(CONCURRENT, "-n", "2", SCRATCH_BARRIER=str(barrier))
    assert p.returncode == 0, p.stdout + p.stderr
    got = kind(sb, "uv")
    assert len(got) == 2
    for r in got:
        assert r["rc"] == 0 and "hello-268" in r["out"], r
        assert r["files"] == sorted(entry_files("aaa")), "the one that waited on the lock found the finished seeding"
        assert r["marker"] is True


# ---------------- AC-268.3 (guard): wheels flow back; a missing or unreadable W only slows ----------------

@pytest.mark.parametrize("uses_uv", [False, True], ids=["no-uv", "uv"])
def test_a_wheel_a_nested_uv_downloaded_flows_back_to_the_wheel_cache_ac_268_3(sb, uses_uv):  # AC-268.3
    if uses_uv and not shutil.which("uv"):
        pytest.skip("the test starts a real uv")
    put_w(sb, "pre")
    extra = {"SCRATCH_UV": "1"} if uses_uv else {}
    p = sb.run(FLOW, SCRATCH_IDS="aaa", **extra)
    assert p.returncode == 0, p.stdout + p.stderr
    assert w_files(sb) == sorted(entry_files("pre") + entry_files("aaa")), "the new wheel is in W after the removal, the old one stays"
    assert not [x for x in sb.W.rglob("*") if x.name.startswith(".tmp-")]


@needs_uv
def test_a_missing_wheel_cache_with_a_nested_uv_passes_ac_268_3(sb):  # AC-268.3
    assert not sb.xdg.exists()
    p = sb.run(FLOW, SCRATCH_IDS="aaa", SCRATCH_UV="1")
    assert p.returncode == 0, p.stdout + p.stderr
    [r] = kind(sb, "uv")
    assert r["rc"] == 0 and "hello-268" in r["out"], r
    assert r["files"] == [], "nothing to seed"
    assert w_files(sb) == sorted(entry_files("aaa")), "the run creates W for the next one"


@needs_uv
@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_an_unreadable_wheel_cache_with_a_nested_uv_passes_ac_268_3(sb):  # AC-268.3
    put_w(sb, "pre")
    sb.W.chmod(0o000)
    try:
        p = sb.run(FLOW, SCRATCH_IDS="aaa", SCRATCH_UV="1")
        assert p.returncode == 0, p.stdout + p.stderr
        [r] = kind(sb, "uv")
        assert r["rc"] == 0 and "hello-268" in r["out"], r
        assert r["files"] == [], "unreadable: nothing seeded"
    finally:
        sb.W.chmod(0o750)   # owner-accessible again so the temp dir can be cleaned up
    assert w_files(sb) == sorted(entry_files("pre"))


# ---------------- AC-268.4 (guard): the developer's cache and the temp root stay as 208 holds them ----------------

def slug(nodeid):
    return re.sub(r"[^A-Za-z0-9._-]", "_", nodeid)[:100] + "-" + hashlib.sha1(nodeid.encode()).hexdigest()[:8]


@pytest.mark.parametrize("workers", WORKERS)
@pytest.mark.parametrize("uses_uv", [pytest.param(False, id="no-uv"), pytest.param(True, id="uv", marks=needs_uv)])
@pytest.mark.parametrize("fail", [False, True], ids=["passing", "failing"])
def test_the_developers_cache_and_the_temp_root_end_as_208_holds_them_ac_268_4(sb, workers, uses_uv, fail):  # AC-268.4
    put_w(sb, "pre")
    before = snapshot(sb.dev_cache)
    extra = {**({"SCRATCH_UV": "1"} if uses_uv else {}), **({"SCRATCH_FAIL": "1"} if fail else {})}
    p = sb.run(ENDS, *workers, **extra)
    assert p.returncode == (1 if fail else 0), p.stdout + p.stderr
    assert snapshot(sb.dev_cache) == before, "the developer's uv cache has the same entries as before"
    if not fail:
        assert not sb.R.exists() or snapshot(sb.R) == {}, sorted(snapshot(sb.R))
        return
    [run] = sb.run_dirs()
    assert {c.name for c in run.iterdir()} == {".lock", "run.json", "failed"}
    assert state_of(run) == "failed"
    [kept] = list((run / "failed").iterdir())
    assert kept.name == slug("test_scratch.py::test_ends")
    assert [f.read_text() for f in kept.rglob("marker.txt")] == ["kept?"]
    assert not [x for x in sb.R.rglob("*") if x.name in ("uv-cache", "temproot", "manifest", ".cplat-runtemp")]


# ---------------- AC-268.5 to .7: measured by hand (A1); the tests hold the deterministic cause ----------------

def test_a_run_without_uv_reads_and_links_none_of_a_large_wheel_cache_ac_268_5(sb):  # AC-268.5, AC-268.6
    """The wall clock (3 runs of one file, the mutation report line) is recorded in the pull request. What makes it fast is held
    here: with many entries in W, a run whose tests start no uv links none of them, so its cost does not grow with W."""
    for i in range(150):
        put_w(sb, f"id{i:03d}")
    before = w_state(sb)
    p = sb.run(PLAIN)
    assert p.returncode == 0, p.stdout + p.stderr
    for r in kind(sb, "plain"):
        assert r["files"] == [] and r["marker"] is False and r["nlinks"] == [1] * 300
    assert w_state(sb) == before


@needs_uv
def test_seeding_happens_once_per_run_not_once_per_uv_start_ac_268_7(sb, tmp_path):  # AC-268.7 (A3)
    """The full-suite and CI timings are recorded in the pull request. What keeps the full suite from getting slower: the seeding
    happens once however many tests start uv, so the marker the first uv start made is untouched by the later ones."""
    barrier = tmp_path / "barrier"
    barrier.mkdir()
    put_w(sb, "aaa")
    p = sb.run(CONCURRENT, "-n", "2", SCRATCH_BARRIER=str(barrier))
    assert p.returncode == 0, p.stdout + p.stderr
    got = kind(sb, "uv")
    assert len(got) == 2 and all(r["marker"] is True for r in got)
    assert got[0]["marker_mtime"] == got[1]["marker_mtime"], "one seeding for both uv starts"
    wait_for(lambda: not list(sb.R.glob(".cplat-removing-*")) if sb.R.exists() else True, 60, what="the removal")
