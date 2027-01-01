import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "cplat"))


def _git_auto_maintenance_off() -> None:
    """#916: no git of a test starts a detached `git maintenance`; it changes .git while a fixture copies the repo.
    Set at import, before module-scoped fixtures build their repos (a monkeypatch would come too late)."""
    count = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    for i, (k, v) in enumerate([("maintenance.auto", "false"), ("gc.auto", "0")], start=count):
        os.environ[f"GIT_CONFIG_KEY_{i}"] = k
        os.environ[f"GIT_CONFIG_VALUE_{i}"] = v
    os.environ["GIT_CONFIG_COUNT"] = str(count + 2)


_git_auto_maintenance_off()


def _own_tmpdir() -> None:
    """#1666: a suite started without `cplat quiet` keeps what its tests leave (uv-<hash>.lock) out of the shared temp folder.
    Set at import in the controller, so xdist workers inherit it; removed when the process ends, or by a later run when this one
    was killed (suitetemp.py)."""
    import atexit
    import tempfile

    if os.environ.get("PYTEST_XDIST_WORKER"):
        return
    import suitetemp
    base = Path(tempfile.gettempdir())
    suitetemp.sweep(base)
    own, _lock = suitetemp.create(base)   # the descriptor stays open, and so the lock held, until the process ends
    os.environ["TMPDIR"] = str(own)
    os.environ["CPLAT_NO_LEFTOVER_SWEEP"] = "1"
    os.environ["CPLAT_UNIT_TMP_ROOT"] = str(own)  # #1899: the per-worktree folders of units started for temporary repos go with the run
    tempfile.tempdir = None
    atexit.register(suitetemp.remove, own)


_own_tmpdir()

import sleepguard

sleepguard.install()  # spec 185: before any cplat module binds time.sleep

pytest_plugins = ["runtemp", "depsmap", "checkoutguard"]  # spec 208: the run's own directory, uv cache and temp root, removed when the run
# passes; spec 212: --deps-record records the dependency map of a full run; #1395: no test moves the checkout

# No bytecode under templates/: tests that import or run templates/*/scripts/*.py in place would create and
# remove __pycache__ while copier scans the tree in another xdist worker (FileNotFoundError in scantree).
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

import pytest
from sleepguard import pytest_runtest_makereport, pytest_runtest_protocol  # noqa: F401  (spec 185: the real-sleep guard)
from sharding import (  # noqa: F401  (spec 112: --shard / --shard-report)
    pytest_addoption,
    pytest_collection_modifyitems,
    pytest_configure,
    pytest_report_collectionfinish,
    pytest_runtest_logreport,
    pytest_sessionfinish,
    pytest_sessionstart,
    pytest_testnodedown,
)


@pytest.fixture(scope="session")
def _gh_guard_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("gh-guard")
    gh = d / "gh"
    from waiting import with_prelude
    gh.write_text(with_prelude('#!/bin/sh\necho "tests never call GitHub: gh $*" >&2\nexit 127\n'))
    gh.chmod(0o755)
    return d


@pytest.fixture(autouse=True)
def _the_subagent_probe_answers_from_a_passing_stream(monkeypatch):
    """Spec 297: no test starts a real probe session. `preflight_session.REAL_RUN` keeps the original; the probe answers with the
    stream of `probe_stream.passing_lines` (every command reached the shell, zero usage) unless a test replaces `run` itself."""
    import preflight_session
    from probe_stream import passing_lines

    def answer(argv, cwd, env):
        return preflight_session.Outcome(lines=passing_lines(argv[argv.index("-p") + 1]), stderr="", returncode=0, timed_out=False)

    monkeypatch.setattr(preflight_session, "run", answer)


@pytest.fixture(autouse=True)
def _trace_of_every_spec_reads_each_file_once(request, monkeypatch):
    """AC-180.4 traces all ~220 specs over the same ~650 test files: 150 000 opens and 300 000 `relative_to` calls, 13 s alone and
    over the 120 s timeout when the machine is loaded. Within that one test each file is read once and each path judged once; the
    answers are the same as without the cache."""
    if request.node.path.name != "test_180_repo_rules.py":
        return
    import functools

    import spec
    real_read, real_ignored = Path.read_text, spec._ignored
    read = functools.lru_cache(maxsize=None)(lambda p, errors: real_read(p, errors=errors))

    def read_text(self, encoding=None, errors=None, newline=None):
        if encoding is None and newline is None and ROOT in self.parents:
            return read(self, errors)
        return real_read(self, encoding, errors) if newline is None else real_read(self, encoding, errors, newline)  # 3.12: no newline

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(spec, "_ignored", functools.lru_cache(maxsize=None)(real_ignored))


@pytest.fixture(autouse=True)
def no_real_github(monkeypatch, _gh_guard_dir):
    """Issue #905: a test that reached the real `gh` hit the account's rate limit and slept in `core.run`'s retry until the
    test timeout. The first `gh` on PATH is a guard that fails at once (exit 127, "tests never call GitHub"); tests that
    need `gh` put their own fake in front of it on PATH or replace the Python seam that calls it."""
    monkeypatch.setenv("PATH", f"{_gh_guard_dir}{os.pathsep}{os.environ.get('PATH', '')}")


@pytest.fixture(autouse=True)
def silent_sessions_are_not_pauses(request, monkeypatch):
    """Spec 184: a fake `claude` that ends silent and fast reads as a usage-limit pause and the run sleeps 5+ minutes. Every
    test but spec 184's own counts a silent session as one that ran long, so no test waits for a pause by accident."""
    if request.node.path.name.startswith("test_184_") or "silent_short_session" in request.node.name:     # spec 210 reads the detect result itself
        return
    import usagelimit
    monkeypatch.setattr(usagelimit, "QUICK_SECONDS", 0)


@pytest.fixture(autouse=True)
def no_real_docker_port(request, monkeypatch):
    """Spec 199: the local Gateway port is asked of docker; tests never ask the developer's. Every test starts with no
    LOCAL_CLUSTER and an empty cache; all but spec 199's own (which fake `docker` on PATH) get "no answer" (port 8088). The search
    for a cluster named after its cluster repo (#1691) finds nothing: it never asks the developer's kubectl."""
    import localcluster
    import localport
    monkeypatch.setattr(localcluster, "_kubectl", lambda args: None)
    monkeypatch.delenv("LOCAL_CLUSTER", raising=False)
    localport.reset()
    if not request.node.path.name.startswith("test_199_"):
        monkeypatch.setattr(localport, "docker_port", lambda cluster: None)


@pytest.fixture(autouse=True)
def no_real_issue_claims(monkeypatch):
    """Spec 082: claims call GitHub; tests never do. Tracked issues look closed (nothing to claim) unless a test
    replaces `claim.gh` itself."""
    import claim
    monkeypatch.setattr(claim, "gh", lambda args, *, cwd: (0, '{"state": "CLOSED"}') if args[:2] == ["issue", "view"] else (0, ""))


@pytest.fixture(autouse=True)
def no_real_milestone_comments(monkeypatch):
    """Spec 158: milestone comments call GitHub; tests never do. `milestones.gh` answers "not available" and the step budget
    starts afresh; the tests of spec 158 install their own fake (`support_158.install`), the real one is `milestones.REAL_GH`."""
    import milestones
    if not hasattr(milestones, "REAL_GH"):
        milestones.REAL_GH = milestones.gh
    monkeypatch.setattr(milestones, "gh", lambda args, *, cwd, timeout: (127, "", "tests never call GitHub"))
    milestones.reset()


@pytest.fixture(autouse=True)
def no_real_registry(monkeypatch):
    """#1003: before a registry "not found" is RED, `system wait` asks the registry itself; tests never do. The image reads as
    missing (the RED of #867/#925); the tests of #1003 replace `envwait.resolves`, those of the real request call `REAL_RESOLVES`."""
    import envwait
    if not hasattr(envwait, "REAL_RESOLVES"):
        envwait.REAL_RESOLVES = envwait.resolves
    monkeypatch.setattr(envwait, "resolves", lambda image: "missing")


@pytest.fixture(autouse=True)
def no_real_grading(monkeypatch):
    """Spec 286: a graded benchmark run fetches the delivered commit and runs the hidden tests (network, uv, minutes); tests never do.
    `grade` answers one passing test. Spec 286's own tests restore the saved original, `runs_bench_grade.REAL_GRADE`."""
    import runs_bench_grade
    if not hasattr(runs_bench_grade, "REAL_GRADE"):
        runs_bench_grade.REAL_GRADE = runs_bench_grade.grade
    monkeypatch.setattr(runs_bench_grade, "grade",
                        lambda workflow, task, repo, pr, state: {"passed": 1, "total": 1, "failing": [], "commit": "0" * 40, "error": None})


@pytest.fixture(autouse=True)
def no_real_suite_times(monkeypatch):
    """Spec 185: the retro reads the suite times of `main` from GitHub; tests never do (no runs). Tests of the real fetch call
    the saved original, `retro_suite.REAL_FETCH`."""
    import retro_suite
    monkeypatch.setattr(retro_suite, "fetch", lambda repo, since: [])


@pytest.fixture(autouse=True)
def no_real_devbox_install(monkeypatch):
    """`cplat update-service` refreshes devbox.lock with `devbox install`; tests never download packages. Tests of the refresh
    itself call the saved original, `update.REAL_REFRESH_DEVBOX_LOCK`."""
    import update
    if not hasattr(update, "REAL_REFRESH_DEVBOX_LOCK"):
        update.REAL_REFRESH_DEVBOX_LOCK = update.refresh_devbox_lock
    monkeypatch.setattr(update, "refresh_devbox_lock", lambda repo, changed: None)


@pytest.fixture(autouse=True)
def isolated_run_store(monkeypatch, tmp_path_factory):
    """Spec 087: run records go to a per-test state dir and never to a real store, whatever the developer's shell exports.
    (Only the environment is touched here: the `runs` module itself is not imported.)"""
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path_factory.mktemp("runs-state")))
    for name in ("CPLAT_RUNS_REPO", "CPLAT_RUN_PARENT", "CPLAT_HEADLESS", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_run_environment(monkeypatch):
    """A test never sees the CPLAT_* variables of the run it is started from (an unattended ship of a platform spec sets
    CPLAT_UNIT, CPLAT_RUN_PARENT, ...), so the suite gives the same result inside and outside a run. Tests set their own."""
    for name in [n for n in os.environ if n.startswith("CPLAT_")]:
        monkeypatch.delenv(name, raising=False)
    # Spec 270 (AC-270.11): a test never sees the load of the machine it runs on; the host tests set their own reading.
    monkeypatch.setenv("CPLAT_HOST_PROBE", "0.0,64.0")


@pytest.fixture(autouse=True)
def no_launcher_platform(monkeypatch):
    """#1135: the dispatcher prefers the platform checkout cplat runs from; a test never sees the checkout it runs in."""
    import dispatch_platform
    monkeypatch.setattr(dispatch_platform, "LAUNCHER", None)


@pytest.fixture(autouse=True)
def isolated_state_home(monkeypatch, tmp_path_factory):
    """Spec 167: the repo merge lock lives under the state home; a test never takes the developer's real lock, and tests in
    parallel never wait for each other's. Tests that need their own state home set XDG_STATE_HOME after this."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("state-home")))


@pytest.fixture(autouse=True)
def gh_state_in_temp(monkeypatch, tmp_path_factory):
    """#1751: `gh` keeps its state (`gh/device-id`, config, cache) below XDG_STATE_HOME, GH_CONFIG_DIR and, when those are unset,
    below $HOME. With HOME empty or relative that is `.local/state/gh/` in the current directory, which is the checkout: CI
    found `.local/state/gh/device-id` there. A test never starts `gh` against a path it does not own: the homes are absolute
    temporary folders, and HOME is one too when it is unset, empty or relative."""
    root = tmp_path_factory.mktemp("gh-state")
    monkeypatch.setenv("GH_CONFIG_DIR", str(root / "gh-config"))
    for name, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache")):
        if not os.path.isabs(os.environ.get(name, "")):
            monkeypatch.setenv(name, str(root / sub))
    if not os.path.isabs(os.environ.get("HOME", "")):
        monkeypatch.setenv("HOME", str(root / "home"))


@pytest.fixture(autouse=True)
def no_real_auto_issues(monkeypatch):
    """Spec 088: automatic issue filing never reaches GitHub in tests. Tests that need GitHub behaviour install their own
    tracker; the switches that move or stop filing are unset, whatever the developer's shell exports."""
    import autoissue

    class _NoGitHub:
        def _refuse(self, *args, **kwargs):
            raise autoissue.TrackerError("tests never call GitHub")
        find = comments = create = comment = _refuse

    monkeypatch.setattr(autoissue, "tracker", lambda: _NoGitHub())
    for name in ("CPLAT_AUTO_ISSUES", "CPLAT_FEEDBACK_REPO"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_leaking_alert_settings(monkeypatch):
    """Spec 092: the shell's alert settings never leak into a test. The seams (`alertissues.tracker`, `alertsources.http_get` /
    `kubectl`) are replaced by each test that needs them: the tests of the real defaults call them with a stubbed transport."""
    for name in ("ALERTS_TOKEN", "ALERTS_QUERY_AUTHORIZATION", "ALERTS_PROMETHEUS_URL", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_network_retries(monkeypatch):
    """Spec 148: a scripted `gh` or git failure that reads like a dropped network fails at once in tests; the tests of the
    retry itself raise `core.NETWORK_RETRY_MAX_WAIT` again."""
    import core
    monkeypatch.setattr(core, "NETWORK_RETRY_MAX_WAIT", 0)


@pytest.fixture(autouse=True)
def no_real_repo_sessions(monkeypatch):
    """Spec 155: a system ship starts each component repo's headless ship as a process; tests never do. `spawn` records the
    start in `appship_proc.SPAWNED` and a started session counts as running; the tests of spec 155 replace both, and the
    tests of the real process call the saved `REAL_SPAWN`. CPLAT_SYSTEM_DIR / CPLAT_PLUGIN_DIRS never leak in."""
    import appship_proc
    if not hasattr(appship_proc, "REAL_SPAWN"):
        appship_proc.REAL_SPAWN, appship_proc.REAL_ALIVE = appship_proc.spawn, appship_proc.alive
    appship_proc.SPAWNED = []

    def fake(clone, spec_id, gitops, parent_run, starts=1, context=None):
        appship_proc.SPAWNED.append((str(clone), spec_id, str(gitops), parent_run, starts))
        return {"pid": 4242, "log": f"{clone}/session.log", "started": "2026-11-08T10:00:00", "starts": starts}
    monkeypatch.setattr(appship_proc, "spawn", fake)
    monkeypatch.setattr(appship_proc, "alive", lambda pid: True)
    for name in ("CPLAT_SYSTEM_DIR", "CPLAT_PLUGIN_DIRS", "CPLAT_PARALLEL_TASKS"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def clock(monkeypatch):
    """The run-clock fixture of test_runs.py for modules that import `mem` / `store` from there under an alias
    (test_autoissue.py imports `clock as run_clock`, which pytest registers as `run_clock`, so `mem` cannot find `clock`).
    test_runs.py defines its own `clock` and overrides this one there."""
    import runs
    from test_runs import Clock
    c = Clock()
    monkeypatch.setattr(runs, "utcnow", c.utcnow)
    monkeypatch.setattr(runs, "monotonic", c.monotonic)
    return c


@pytest.fixture(autouse=True)
def no_leaking_telemetry_settings(monkeypatch):
    """Spec 101: the shell's OpenTelemetry settings never leak into a test (they would turn export on for fake sessions)."""
    import os
    for name in list(os.environ):
        if name.startswith(("OTEL_", "CPLAT_OTLP_")) or name in ("CPLAT_KUBE_CONTEXT", "CLAUDE_CODE_ENABLE_TELEMETRY"):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session")
def shared_renders(tmp_path_factory):
    """Spec 112: renders shared by the tests of one process; they live in this run's basetemp only."""
    from shared_render import SharedRenders
    return SharedRenders(tmp_path_factory.mktemp("shared-renders"))


@pytest.fixture()
def new_service(shared_renders):
    """Spec 112: `new_service(argv)` is `newsvc.main(argv)` for an argv with `--dir D`, returning `D/<name>` as a private
    copy of a render made once per process."""
    import newsvc
    from shared_render import service_key

    def make(argv: list[str]) -> Path:
        is_system = "--shape" in argv and argv[argv.index("--shape") + 1:][:1] == ["system"]
        if "--system" not in argv and not is_system:
            argv = [*argv, "--system", "acme/shop-gitops"]   # spec 248: every component but a system repo names its system
        key, name, rest = service_key(argv)
        dest_root = Path(argv[argv.index("--dir") + 1])

        def build(workdir: Path) -> Path:
            code = newsvc.main([*rest, "--dir", str(workdir)])
            if code:
                raise RuntimeError(f"newsvc exited with {code}")
            return workdir / name

        dest_root.mkdir(parents=True, exist_ok=True)
        return shared_renders.copy(key, build, dest_root / name)

    return make


@pytest.fixture(autouse=True)
def short_guard_poll(monkeypatch):
    """Spec 202: the loop guard looks at a running fake session every 10 s (`headless.GUARD_POLL`); under load a fake session
    outlives the guard's first second, so a test that does not fake the clock polls without sleeping 10 s. The tests of
    the guard replace `headless.sleep` with the fake clock."""
    import headless
    monkeypatch.setattr(headless, "sleep", lambda seconds: None)


@pytest.fixture(autouse=True)
def no_real_claude_home(monkeypatch, tmp_path_factory):
    """Spec 207: the preflight reads Claude Code's config (trust, plugins) and makes a model check call; tests never touch the
    developer's `~/.claude.json` or plugins, or call a model. The config is an empty per-test folder and the call passes with
    zero usage. Spec 207's own tests install their seams, or call the saved originals `REAL_CONFIG_FILE`, `REAL_PLUGINS_DIR`
    and `preflight_probe.REAL_MODEL_CALL`."""
    import preflight_probe
    import preflight_trust
    if not hasattr(preflight_trust, "REAL_CONFIG_FILE"):
        preflight_trust.REAL_CONFIG_FILE, preflight_trust.REAL_PLUGINS_DIR = preflight_trust.config_file, preflight_trust.plugins_dir
    home = tmp_path_factory.mktemp("claude-home")
    monkeypatch.setattr(preflight_trust, "config_file", lambda: home / ".claude.json")
    monkeypatch.setattr(preflight_trust, "plugins_dir", lambda: home / "plugins")
    zero = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "cost_usd": 0.0}
    monkeypatch.setattr(preflight_probe, "model_call", lambda model: preflight_probe.CallResult(ok=True, error="", offline=False, usage=dict(zero)))


@pytest.fixture(autouse=True)
def no_real_preflight_waits(monkeypatch):
    """The preflight tries a gh login that reports "not logged in" three times, 15 s and 30 s apart
    (`preflight.GH_LOGIN_WAITS`); no test sleeps for it. Spec 207's own tests record the waits themselves."""
    import preflight
    monkeypatch.setattr(preflight, "sleep", lambda seconds: None)


@pytest.fixture(autouse=True)
def no_plugin_check(monkeypatch):
    """#1342: the plugin pre-flight never reads the developer's installed_plugins.json; tests of it turn it back on."""
    monkeypatch.setenv("CPLAT_PLUGIN_CHECK", "off")


@pytest.fixture(autouse=True)
def reviewer_off(monkeypatch):
    """spec 287: no test starts a reviewer session; the tests of spec 287 remove it."""
    monkeypatch.setenv("CPLAT_REVIEW", "off")


@pytest.fixture(autouse=True)
def no_longer_give_up_cap(monkeypatch):
    """A longer `cplat quiet` cap of the developer's shell never reaches a test: tests lower the cap through the module."""
    monkeypatch.delenv("CPLAT_QUIET_GIVE_UP_SECONDS", raising=False)
    monkeypatch.delenv("CPLAT_WAIT_CHILD", raising=False)   # a test run detached by `cplat headless` (#1414) has it set


@pytest.fixture(autouse=True)
def own_test_runs_registry(monkeypatch, tmp_path_factory):
    """#1633: the registry of live test-fast runs a test sees is its own, never the machine's."""
    monkeypatch.setenv("CPLAT_TEST_RUNS_DIR", str(tmp_path_factory.mktemp("test-runs")))


@pytest.fixture(autouse=True)
def no_system_ship_preflight(monkeypatch):
    """#1371: `cplat system ship start` never reads the developer's Claude Code trust record or calls gh for secrets; its own
    tests turn it back on."""
    monkeypatch.setenv("CPLAT_SYSTEM_PREFLIGHT", "0")
