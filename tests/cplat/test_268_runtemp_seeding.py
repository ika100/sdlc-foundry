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
import sys
import zipfile

import pytest

from runtemp_support import Sandbox, snapshot, state_of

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
    """uv by name through PATH, offline. With SCRATCH_WHEELS the inline script of SCRATCH_SCRIPT depends on a wheel from that
    directory; else the script has no dependencies."""
    wheels = os.environ.get("SCRATCH_WHEELS")
    if wheels:
        script, more = os.environ["SCRATCH_SCRIPT"], ["--no-index", "--find-links", wheels]
    else:
        script, more = str(tmp_path / "s.py"), []
        (tmp_path / "s.py").write_text(SCRIPT)
    env = dict(os.environ, UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never")
    return subprocess.run(["uv", "run", "--no-project", "--python", sys.executable, *more, *args, script], env=env,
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

def meet(mark, other):
    """Both tests must be here at once: a test that waits in vain fails, so a lone worker cannot fall through."""
    barrier = os.environ["SCRATCH_BARRIER"]
    write(os.path.join(barrier, mark), "")
    deadline = time.time() + 30
    while not os.path.exists(os.path.join(barrier, other)):
        assert time.time() < deadline, f"{other} never arrived: the two tests did not run on different workers at once"
        time.sleep(0.02)   # fake-delay: the scratch run's barrier poll, no waiting helper in a nested suite


def uv_together(name, other, tmp_path):
    meet(name + ".ready", other + ".ready")
    p = run_uv(tmp_path)
    first = os.stat(MARK).st_mtime_ns if os.path.exists(MARK) else None   # the marker as this test's own uv left it
    meet(name + ".done", other + ".done")   # both uv runs have ended
    record("uv", rc=p.returncode, out=p.stdout, err=p.stderr[-500:], first_mtime=first)


def test_uv_a(tmp_path):
    uv_together("a", "b", tmp_path)


def test_uv_b(tmp_path):
    uv_together("b", "a", tmp_path)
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

OTHER = HELPERS + """

def test_o_1(tmp_path):
    record("plain")


def test_o_2(tmp_path):
    record("plain")
"""


def warm_w(sb):
    """Fill W with a real wheel: a tiny wheel built here, installed by a real offline uv into a throwaway cache, whose archive and
    pointer are copied into W. The archive is then edited (VALUE = 'warm'), so only a run that really reads W's copy prints
    `warm`; a run that unpacks the wheel itself prints `268`. Returns the environment the scratch tests need."""
    base = sb.base / "warm"
    wheels = base / "wheels"
    wheels.mkdir(parents=True)
    dist = "tinydep268-1.0.dist-info"
    with zipfile.ZipFile(wheels / "tinydep268-1.0-py3-none-any.whl", "w") as z:
        z.writestr("tinydep268.py", "VALUE = 268\n")
        z.writestr(f"{dist}/METADATA", "Metadata-Version: 2.1\nName: tinydep268\nVersion: 1.0\n")
        z.writestr(f"{dist}/WHEEL", "Wheel-Version: 1.0\nGenerator: x\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr(f"{dist}/RECORD", "")
    script = base / "warm_script.py"
    script.write_text('# /// script\n# requires-python = ">=3.8"\n# dependencies = ["tinydep268"]\n# ///\n'
                      "import tinydep268\nprint(tinydep268.VALUE)\n")
    cache = base / "cache"
    env = {k: v for k, v in os.environ.items() if not k.startswith("UV_")}
    env.update(UV_CACHE_DIR=str(cache), UV_OFFLINE="1")
    p = subprocess.run(["uv", "run", "--no-project", "--no-index", "--find-links", str(wheels), "--python", sys.executable,
                        str(script)], env=env, capture_output=True, text=True, timeout=100)
    assert p.returncode == 0 and p.stdout.strip() == "268", p.stdout + p.stderr
    sb.W.mkdir(parents=True)
    for bucket in cache.iterdir():
        if bucket.name.startswith(("archive-v", "wheels-v")):
            shutil.copytree(bucket, sb.W / bucket.name)
    patched = list(sb.W.glob("archive-v*/*/tinydep268.py"))
    assert len(patched) == 1, "uv unpacked the wheel into one archive"
    patched[0].chmod(0o644)
    patched[0].write_text("VALUE = 'warm'\n")
    assert w_files(sb), "W holds the wheel's archive"
    return {"SCRATCH_WHEELS": str(wheels), "SCRATCH_SCRIPT": str(script)}


def run_suite(sb, suite, *args, **extra_env):
    cmd = [sys.executable, "-m", "pytest", "-p", "runtemp", "-p", "no:cacheprovider", "-q", *args]
    done = subprocess.run(cmd, cwd=suite, env=sb.env(**extra_env), capture_output=True, text=True, timeout=100)
    sb.wait_removed()
    return done


# (arguments, whether the suite has two more files, non-uv tests that run before the uv test on its worker)
SCENARIOS = [
    pytest.param(["test_scratch.py::test_uv"], False, 0, id="alone"),
    pytest.param(["test_scratch.py"], False, 2, id="file"),
    pytest.param(["-k", "test_a_1 or test_a_2 or test_uv"], False, 2, id="after-non-uv-tests"),
    pytest.param([], True, 2, id="full-suite-of-three-files"),
]


@needs_uv
@pytest.mark.parametrize("workers", [[], ["-n", "auto", "--dist", "loadfile"]], ids=["serial", "auto"])
@pytest.mark.parametrize(("args", "more_files", "before"), SCENARIOS)
def test_a_nested_uv_run_offline_finds_the_warm_cache_ac_268_2(sb, args, more_files, before, workers):  # AC-268.2
    warm = warm_w(sb)   # loadfile: one worker runs the scratch file in order
    warm_files = w_files(sb)
    suite = sb.suite(UV_TESTS)
    if more_files:   # a full suite of three files: non-uv tests in a file before and in one after the uv file
        (suite / "test_a_other.py").write_text(OTHER)
        (suite / "test_z_other.py").write_text(OTHER)
    p = run_suite(sb, suite, *workers, *args, **warm)
    assert p.returncode == 0, p.stdout + p.stderr
    records = sb.records()
    [r] = kind(sb, "uv")
    assert r["rc"] == 0 and r["out"].strip() == "warm", "the script ran from the archive of W, offline: " + str(r)
    assert r["files"] == warm_files, "the first uv start seeded W's entries into the run's cache"
    assert r["marker"] is True, "`.cplat-runtemp/seeded` exists once uv started"
    earlier = [x for x in records[: records.index(r)] if x["kind"] == "plain" and x["worker"] == r["worker"]]
    assert len(earlier) >= before, "non-uv tests ran before the uv test on its worker"
    assert all(x["marker"] is False and x["files"] == [] for x in earlier), "and they seeded nothing"


@needs_uv
def test_two_workers_starting_uv_at_the_same_time_both_succeed_ac_268_2(sb):  # AC-268.2
    (sb.base / "barrier").mkdir()
    warm = warm_w(sb)
    warm_files = w_files(sb)
    p = sb.run(CONCURRENT, "-n", "2", SCRATCH_BARRIER=str(sb.base / "barrier"), **warm)
    assert p.returncode == 0, p.stdout + p.stderr
    got = kind(sb, "uv")
    assert len(got) == 2 and len({r["worker"] for r in got}) == 2, "one on each of two workers, both there at once (the barrier)"
    for r in got:
        assert r["rc"] == 0 and r["out"].strip() == "warm", r
        assert r["files"] == warm_files, "the one that waited on the lock found the finished seeding"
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
def test_seeding_happens_once_per_run_not_once_per_uv_start_ac_268_7(sb):  # AC-268.7 (A3)
    """The full-suite and CI timings are recorded in the pull request. What keeps the full suite from getting slower: the seeding
    happens once however many tests start uv, so the marker the first uv start made is untouched by the later ones."""
    (sb.base / "barrier").mkdir()
    warm = warm_w(sb)
    p = sb.run(CONCURRENT, "-n", "2", SCRATCH_BARRIER=str(sb.base / "barrier"), **warm)
    assert p.returncode == 0, p.stdout + p.stderr
    got = kind(sb, "uv")
    assert len(got) == 2 and len({r["worker"] for r in got}) == 2
    assert all(r["marker"] is True and r["first_mtime"] is not None for r in got)
    # each first_mtime was taken right after its own uv, each marker_mtime after both had ended: one seeding means all four agree
    assert {r["first_mtime"] for r in got} | {r["marker_mtime"] for r in got} == {got[0]["marker_mtime"]}
