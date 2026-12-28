"""`smoke`: run a repo's smoke tests against a deployed environment (spec 091, ADR-040).

Every deployable template ships `devbox run smoke`, which prints the same result lines whatever the runner (`PASS|FAIL|SKIP  <id>`
and `smoke: <p> passed, <f> failed, <s> skipped`). This module reads only those lines, so it has no per-shape code. Ship deploy
(spec 091) and the staging promotion (spec 093) use `run_smoke`, `file_issue` and `SmokeResult.section`.

  cplat instance verify [ENV] [--base-url URL] [--spec SPEC] [--timeout 600] [--no-retry] [--json]

Exit codes: 0 passed or passed on retry, 1 red or timed out, 3 not run. It files no issue and touches no ship state.

#474: the recipe gets `SMOKE_ENV=<env>` and `SMOKE_READ_ONLY` (`1` outside dev, else `0`). With `SMOKE_READ_ONLY=1` the template's
harness leaves out the smoke tests marked as writing data, so only dev gets smoke data. Outside dev, a run in which no test passed
(every smoke test writes, or there is none) is `not-run` with a reason that says so: it never counts as a pass.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import yaml

import autoissue
import core
import feedback
import localport
import model
import runs
import spec as specmod
from core import PlatformError, run

OUTCOMES = ("passed", "passed-on-retry", "red", "timed-out", "not-run")
LIMIT_S, RETRY_DELAY_S, TAIL_LINES = 600, 30, 60
# #1021: a probe that times out right after a rollout is tried again this often, this far apart; a refused connection is not
PROBE_RETRIES, PROBE_DELAY_S = 3, 10.0
ENV_ATTEMPTS = 3                    # spec 105: an environment failure is tried up to 3 times in total
GATEWAY = {502, 503, 504}
RECIPE_FAILED = "(smoke recipe)"
TIMED_OUT = "(timed out)"
DEFAULT_LOCAL_PORT = model.DEFAULT_LOCAL_PORT
RESULT = re.compile(r"^(PASS|FAIL|SKIP)  (\S.*?)\s*$")
SUMMARY = re.compile(r"^smoke: (\d+) passed, (\d+) failed, (\d+) skipped\s*$")
WORDS = {"PASS": "passed", "FAIL": "failed", "SKIP": "skipped"}
KINDS = {v: k for k, v in WORDS.items()}
WRITE_ENVS = ("dev",)               # #474: the only environment whose smoke tests may create or change data


def read_only(env: str) -> bool:
    """True outside dev: smoke there runs only the tests that do not write (#474)."""
    return env not in WRITE_ENVS


def no_read_only_test(env: str, skipped: int) -> str:
    return (f"no read-only smoke test ran in {env}: smoke tests that write data run only in dev"
            + (f" ({skipped} skipped)" if skipped else "")
            + "; add a read-only smoke check (the repo's CLAUDE.md, Smoke tests)")


def gh(args: list[str], *, cwd: Path | None = None, check: bool = True) -> str:
    """`gh` wrapper (tests replace this)."""
    return run(["gh", *args], cwd=cwd, check=check).stdout


def sleep(seconds: float) -> None:   # tests replace this
    time.sleep(seconds)


def monotonic() -> float:            # tests replace this
    return time.monotonic()


@dataclass
class Attempt:
    exit_code: int | None            # None: timed out
    tests: list[tuple[str, str]]     # ("PASS" | "FAIL" | "SKIP", id) in run order
    passed: int
    failed: int
    skipped: int
    output: str
    duration_s: float


@dataclass
class SmokeResult:
    env: str
    outcome: str
    base_url: str | None
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    tests: list[dict] = field(default_factory=list)
    failing: list[str] = field(default_factory=list)
    flaky: list[str] = field(default_factory=list)
    retried: bool = False
    duration_s: float = 0.0
    reason: str | None = None
    tail: str = ""
    criteria: dict[str, str] = field(default_factory=dict)
    digest: str | None = None            # spec 105: the image digest the cluster ran when the smoke started
    failure_class: str | None = None     # spec 105: "environment" | "application" for a red run
    attempts: int = 1
    skip: bool = False                   # spec 258: the component has no URL (scheduled); nothing to smoke, not a failure

    @property
    def read_only(self) -> bool:
        return read_only(self.env)

    @property
    def ok(self) -> bool:
        return self.outcome in {"passed", "passed-on-retry"}

    def row(self, issue: str | None = None) -> str:
        """The `Smoke (dev)` value of the final report. `issue` is a URL, or `not filed: <reason>`."""
        if self.outcome == "passed":
            return f"{self.passed}/{self.passed + self.failed + self.skipped} passed"
        if self.outcome == "passed-on-retry":
            return "passed on retry"
        if self.skip:
            return "skipped (no URL)"
        if self.outcome == "not-run":
            return f"not run: {self.reason}"
        return f"red ({len(self.failing)} failing" + (f", issue {issue}" if issue else "") + ")"

    def unchecked(self) -> list[str]:
        return [ac for ac, v in self.criteria.items() if v == "unchecked"]

    def lines(self) -> list[str]:
        if self.skip:
            return [self.reason or ""]
        if self.outcome == "not-run":
            out = [f"smoke not run: {self.reason}"]
            out += [f"{KINDS[t['result']]}  {t['id']}" for t in self.tests]
            return [*out, f"unchecked (smoke) criteria: {', '.join(self.criteria) or 'none'}"]
        out = [f"smoke ({self.env}) against {self.base_url}:"]
        if self.read_only:
            out.append(f"read-only ({self.env}): smoke tests marked as writing data are not run outside dev")
        out += [f"{KINDS[t['result']]}  {t['id']}" for t in self.tests]
        if self.outcome == "timed-out":
            out.append(self.reason or f"timed out after {LIMIT_S}s")
        else:
            out.append(f"smoke: {self.passed} passed, {self.failed} failed, {self.skipped} skipped")
        if self.retried:
            out.append(f"retried after {RETRY_DELAY_S}s: " + (f"{len(self.failing)} failing again" if not self.ok else "passed"))
        out += [f"criterion {ac} (smoke): {v}" for ac, v in self.criteria.items()]
        if not self.ok:
            if self.failure_class:
                out.append(f"failure class: {self.failure_class}")
            if self.failure_class == "environment" and self.reason:
                out.append(self.reason)
            out.append("failing: " + ", ".join(self.failing))
            out.append(f"--- smoke output (last {TAIL_LINES} lines, secrets redacted) ---")
            out += self.tail.splitlines()
        return out

    def section(self, filed: dict | None = None) -> dict:
        return {"env": self.env, "outcome": self.outcome, "base_url": self.base_url, "passed": self.passed,
                "failed": self.failed, "skipped": self.skipped, "total": self.passed + self.failed + self.skipped,
                "duration_s": round(self.duration_s, 1), "retried": self.retried, "flaky": list(self.flaky),
                "reason": self.reason, "criteria": dict(self.criteria), "failing": list(self.failing), "filed": filed,
                "digest": self.digest, "class": self.failure_class, "attempts": self.attempts, "read_only": self.read_only}


# ---------------- the recipe ----------------

def has_recipe(repo: Path) -> bool:
    try:
        data = json.loads((repo / "devbox.json").read_text())
    except (OSError, ValueError):
        return False
    scripts = (data.get("shell") or {}).get("scripts") if isinstance(data, dict) else None
    return isinstance(scripts, dict) and "smoke" in scripts


def parse(output: str, exit_code: int | None) -> tuple[list[tuple[str, str]], int, int, int]:
    """Only the contract lines count. A recipe that failed without a FAIL line is one failure."""
    tests: list[tuple[str, str]] = []
    counts: tuple[int, int, int] | None = None
    for ln in output.splitlines():
        if m := RESULT.match(ln):
            tests.append((m.group(1), m.group(2)))
        elif m := SUMMARY.match(ln):
            counts = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if exit_code not in (0, None) and not any(k == "FAIL" for k, _ in tests):
        tests.append(("FAIL", RECIPE_FAILED))
        counts = None
    p, f, s = counts or tuple(sum(1 for k, _ in tests if k == w) for w in ("PASS", "FAIL", "SKIP"))
    return tests, p, f, s


def run_recipe(repo: Path, base_url: str, timeout: float, env_name: str = "dev") -> Attempt:
    """`devbox run smoke` against `base_url` in its own process group; at `timeout` the whole group is killed. The recipe
    learns the environment (`SMOKE_ENV`) and whether it may write (`SMOKE_READ_ONLY`, #474)."""
    t0 = monotonic()
    env = {**os.environ, "SMOKE_BASE_URL": base_url, "SMOKE_ENV": env_name,
           "SMOKE_READ_ONLY": "1" if read_only(env_name) else "0"}
    try:
        proc = subprocess.Popen(["devbox", "run", "smoke"], cwd=repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", start_new_session=True)
    except OSError as e:
        out = f"cannot run `devbox run smoke`: {e}"
        return Attempt(127, [("FAIL", RECIPE_FAILED)], 0, 1, 0, out, monotonic() - t0)
    timed_out = False
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out = ""
    out = out or ""
    if timed_out:
        return Attempt(None, [], 0, 0, 0, out, monotonic() - t0)
    tests, p, f, s = parse(out, proc.returncode)
    return Attempt(proc.returncode, tests, p, f, s, out, monotonic() - t0)


def reachable(url: str, timeout: float = 10.0) -> str | None:
    """None when `url` answers with any HTTP status; else the error text."""
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout).close()
    except urllib.error.HTTPError:
        return None
    except urllib.error.URLError as e:
        return str(e.reason)
    except Exception as e:  # noqa: BLE001  (timeouts, TLS, resets: all mean unreachable)
        return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
    return None


def _probe(url: str) -> str | None:
    """`reachable`, tried again PROBE_RETRIES times while it times out (#1021: the first request after a rollout can be slow)."""
    err = reachable(url)
    for _ in range(PROBE_RETRIES):
        if not err or "timed out" not in err.lower():
            break
        sleep(PROBE_DELAY_S)
        err = reachable(url)
    return err


def status(url: str, timeout: float = 10.0) -> int | str:
    """The HTTP status `url` answers with, or the error text when it does not answer (tests replace this)."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as r:
            return int(r.status)
    except urllib.error.HTTPError as e:
        return int(e.code)
    except urllib.error.URLError as e:
        return str(e.reason)
    except Exception as e:  # noqa: BLE001  (timeouts, TLS, resets: all mean unreachable)
        return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__


BROWSER_BROKEN = re.compile(
    r"error while loading shared libraries|Host system is missing dependencies|Fontconfig error|"
    r"Executable doesn't exist at|FATAL:third_party/skia", re.I)
BROWSER_INSTALL = ("the test browser cannot start on this machine (missing system libraries or fonts): "
                   "run `npx playwright install --with-deps chromium` (Linux), then resume")


def browser_broken(attempt: Attempt) -> bool:
    """#1708: the smoke browser itself cannot start or crashes on every page: the machine is at fault, not the code."""
    return not any(k == "PASS" for k, _ in attempt.tests) and bool(BROWSER_BROKEN.search(attempt.output or ""))


def classify(base_url: str, attempt: Attempt) -> str:
    """Spec 105: `environment` when the base URL does not answer (or answers 502/503/504) and every test of the attempt
    failed; otherwise `application`. #1708: also `environment` when the test browser cannot run."""
    if browser_broken(attempt):
        return "environment"
    if not attempt.tests or any(k != "FAIL" for k, _ in attempt.tests):
        return "application"
    try:
        answer = status(base_url)
    except Exception:  # noqa: BLE001  (a probe never changes the outcome)
        return "application"
    return "environment" if isinstance(answer, str) or answer in GATEWAY else "application"


# ---------------- results ----------------

def not_run(env: str, reason: str, smoke_acs: list[str]) -> SmokeResult:
    return SmokeResult(env=env, outcome="not-run", base_url=None, reason=reason, criteria={ac: "unchecked" for ac in smoke_acs})


def skip_line(component: str, reason: str) -> str:
    return f"{component}: no URL ({reason}), smoke skipped"


def is_skip(text: str | None) -> bool:
    return bool(text) and re.fullmatch(r"\S+: no URL \([^()]+\), smoke skipped", text or "") is not None


def skipped(env: str, line: str, smoke_acs: list[str]) -> SmokeResult:
    """Spec 258: a component without a URL has no smoke to run: not-run with the skip line as the reason."""
    return SmokeResult(env=env, outcome="not-run", base_url=None, reason=line, skip=True,
                       criteria={ac: "unchecked" for ac in smoke_acs})


def _failing(a: Attempt) -> list[str]:
    return sorted(i for k, i in a.tests if k == "FAIL")


def _tail(a: Attempt) -> str:
    lines = [ln for ln in a.output.splitlines() if ln.strip()][-TAIL_LINES:]
    return feedback.redact("\n".join(lines))


def _criteria(repo: Path, spec: specmod.Spec | None, tests: list[tuple[str, str]]) -> dict[str, str]:
    if spec is None or not spec.smoke_acs():
        return {}
    shape = spec.meta.get("shape") or specmod.repo_shape(repo)
    tag = specmod.smoke_tag(shape)
    files = specmod.smoke_trace(repo, spec, specmod.smoke_globs(shape, repo), tag) if tag else {}
    out: dict[str, str] = {}
    for ac in spec.smoke_acs():
        mine = set(files.get(ac, []))
        got = {w: any(i.split("::", 1)[0] in mine for k, i in tests if k == w) for w in ("PASS", "FAIL")}
        out[ac] = "failed" if got["FAIL"] else "passed" if got["PASS"] else "unchecked"
    return out


def _result(repo: Path, spec: specmod.Spec | None, env: str, url: str, a: Attempt, outcome: str, **kw) -> SmokeResult:
    if kw.get("failure_class") == "environment" and browser_broken(a):
        kw.setdefault("reason", BROWSER_INSTALL)
    failing = [TIMED_OUT] if outcome == "timed-out" else _failing(a)
    if outcome.startswith("passed") and read_only(env) and not a.passed:
        # #474: outside dev the writing tests are left out; a run that checked nothing is not a pass
        kw.pop("flaky", None)
        res = SmokeResult(env=env, outcome="not-run", base_url=url, passed=0, failed=0, skipped=a.skipped,
                          tests=[{"id": i, "result": WORDS[k]} for k, i in a.tests], reason=no_read_only_test(env, a.skipped),
                          **kw)
        res.criteria = {ac: "unchecked" for ac in (spec.smoke_acs() if spec else [])}
        return res
    return SmokeResult(
        env=env, outcome=outcome, base_url=url, passed=a.passed, failed=a.failed, skipped=a.skipped,
        tests=[{"id": i, "result": WORDS[k]} for k, i in a.tests], failing=[] if outcome.startswith("passed") else failing,
        tail="" if outcome.startswith("passed") else _tail(a), criteria=_criteria(repo, spec, a.tests), **kw)


def run_smoke(repo: Path, base_url: str, *, env: str = "dev", spec: specmod.Spec | None = None, timeout: float = LIMIT_S,
              retry_delay: float = RETRY_DELAY_S, retry: bool = True, probe: str | None = None) -> SmokeResult:
    """Run the repo's smoke recipe against `base_url`. A failing or missing runner is an outcome, never an exception."""
    acs = spec.smoke_acs() if spec else []
    base_url = base_url.rstrip("/")
    if not has_recipe(repo):
        return not_run(env, "the repo has no smoke recipe (update it with /platform:update)", acs)
    if probe and (err := _probe(base_url + probe)):
        return not_run(env, f"dev URL {base_url} is not reachable: {err}" if env == "dev" else f"{env} URL {base_url} is not reachable: {err}", acs)
    t0 = monotonic()
    first = run_recipe(repo, base_url, timeout, env)
    if first.exit_code is None:
        return _result(repo, spec, env, base_url, first, "timed-out", duration_s=monotonic() - t0, reason=f"timed out after {int(timeout)}s")
    if first.exit_code == 0 and not first.failed:
        return _result(repo, spec, env, base_url, first, "passed", duration_s=monotonic() - t0)
    cls = classify(base_url, first)
    if not retry:
        return _result(repo, spec, env, base_url, first, "red", duration_s=monotonic() - t0, failure_class=cls)
    attempts, last, flaky = 1, first, _failing(first)
    while attempts < (ENV_ATTEMPTS if cls == "environment" else 2):
        if attempts >= 2 and monotonic() - t0 + retry_delay > timeout:
            break                                  # no attempt starts past the limit (AC-091.8)
        sleep(retry_delay)
        last = run_recipe(repo, base_url, max(timeout - (monotonic() - t0), 1), env)   # only the time left of the limit
        attempts += 1
        took = monotonic() - t0
        if last.exit_code is None:
            return _result(repo, spec, env, base_url, last, "timed-out", duration_s=took, retried=True, attempts=attempts,
                           reason=f"timed out after {int(timeout)}s")
        if last.exit_code == 0 and not last.failed:
            return _result(repo, spec, env, base_url, last, "passed-on-retry", duration_s=took, retried=True, flaky=flaky,
                           attempts=attempts)
        cls = classify(base_url, last)
    return _result(repo, spec, env, base_url, last, "red", duration_s=monotonic() - t0, retried=True, attempts=attempts,
                   failure_class=cls)


# ---------------- the dev URL ----------------

def _slug(repo: Path) -> str:
    url = run(["git", "remote", "get-url", "origin"], cwd=repo, check=False).stdout.strip()
    found = core.parse_remote(url)             # any GitHub host (#1358)
    return found[1] if found else repo.name


def _read(slug: str, path: str, repo: Path) -> dict | None:
    try:
        text = gh(["api", f"repos/{slug}/contents/{path}", "-H", "Accept: application/vnd.github.raw"], cwd=repo, check=False)
        data = yaml.safe_load(text) if text and text.strip() else None
    except (PlatformError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


READ_RETRY_S = 5   # one retry of the system repo listing: a failed `gh` call is often transient (#369)


def _app_dirs(slug: str, repo: Path, retry: bool = True) -> tuple[list[str] | None, str]:
    """(app dirs, "") or (None, why): the system repo's applications/ folders; a failed call is retried once."""
    why = ""
    for attempt in range(2 if retry else 1):
        if attempt:
            sleep(READ_RETRY_S)
        try:
            data = json.loads(gh(["api", f"repos/{slug}/contents/applications"], cwd=repo) or "null")
        except PlatformError as e:
            why = str(e).splitlines()[0][-200:]
            continue
        except ValueError:
            return None, "the GitHub API answered no JSON"
        if not isinstance(data, list):
            return None, "it has no applications/ folder"
        return [e["name"] for e in data if isinstance(e, dict) and e.get("type") == "dir" and e.get("name")], ""
    return None, why


def pinned_image(repo: Path, apps: list[str], service: str, env: str) -> str | None:
    """The image tag the linked system repo pins the service to in `env` (for example sha-<40>), or None."""
    me = _slug(repo)
    for slug in apps:
        dirs, _ = _app_dirs(slug, repo)
        for a in dirs or []:
            m = model.load_remote(a, lambda p, slug=slug: _read(slug, p, repo))
            c = m.find_component(me, service)
            inst = m.instance(c.name, env) if c else None
            if inst is not None:
                return inst.tag
    return None


def record(repo: Path, res: SmokeResult, image: str | None, spec_id: str | None) -> str | None:
    """Write the outcome to the run store as a `verify` record, so the prod evidence finds a smoke run by hand (#422).
    Never raises: recording never changes the verify's result."""
    try:
        rid = runs.start("verify", repo=runs.repo_slug(repo), spec=spec_id)
        at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        runs.set_section(rid, "smoke", {**res.section(), "image": image, "at": at})
        runs.finish(rid, "done" if res.ok else "failed")
        return rid
    except Exception:  # noqa: BLE001
        return None


def follow_staging(repo: Path, apps: list[str], service: str, res: SmokeResult, image: str | None,
                   rid: str | None) -> list[str]:
    """Spec 142 (AC-142.4): staging set to `after-dev-smoke` follows every build that passes its dev smoke, not only a ship's.
    After a green `instance verify dev`, the same decision as a ship's (staging.decide), the digest of the smoked build
    checked against the registry, then the system repo's pin-staging workflow is dispatched. Never raises."""
    import registry
    import ship
    import staging
    try:
        d = staging.decide(repo, {"deployed": image or ""}, apps, service, res)
        if d.action != "promote":
            return [f"Promotion (staging): not promoted: {d.reason}"]
        found = staging._find(repo, apps, service)
        current = registry.digest(registry.image_name({"image": found[2].image} if found else None, ship.service_slug(repo)), d.tag)
        if not res.digest or current != res.digest:
            return [f"Promotion (staging): not promoted: the digest of {d.tag} is not the one dev smoked ({res.digest} vs {current})"]
        staging.gh(["api", f"repos/{d.app}/dispatches", "-f", "event_type=pin-staging",
                    "-f", f"client_payload[service]={d.service}", "-f", f"client_payload[tag]={d.tag}",
                    "-f", "client_payload[spec]=instance-verify", "-f", f"client_payload[smoke]={res.row()}",
                    "-f", f"client_payload[record]={staging.record_url(rid) or ''}"], cwd=repo, check=True)
        return [f"Promotion (staging): dispatched pin-staging {d.service} {d.tag} to {d.app} (staging follows a green dev smoke)"]
    except Exception as e:  # noqa: BLE001  (a promotion that cannot start never changes the verify result)
        return [f"Promotion (staging): not promoted: {e}"]


def dev_url(repo: Path, apps: list[str], service: str, *, env: str = "dev") -> tuple[str | None, str | None]:
    """(url, None) or (None, reason): the URL the linked system repo publishes for the service (same values as the HTTPRoute)."""
    me = _slug(repo)
    localport.use_repo(repo)
    unread: list[str] = []
    for slug in apps:
        dirs, why = _app_dirs(slug, repo)
        if dirs is None:
            unread.append(f"{slug}: {why}" if why else slug)
            continue
        for a in dirs:
            m = model.load_remote(a, lambda p, slug=slug: _read(slug, p, repo))
            c = m.find_component(me, service)
            if c is None:
                continue
            if (skip := m.no_url_reason(c.name)):
                return None, skip_line(c.name, skip)
            url, why = m.url(c.name, env) if m.instance(c.name, env) else (None, f"not exposed in {env}")
            return (url, None) if url else (None, f"{service} has no {env} URL ({why})")
    if unread and len(unread) == len(apps):
        return None, f"{service} has no {env} URL (could not read the system repo {'; '.join(unread)})"
    return None, f"{service} has no {env} URL (not in the linked system repo)"


def env_context_for(repo: Path, apps: list[str], service: str, env: str, explicit: str | None) -> str | None:
    """Spec 201: the kube context of the cluster that runs `env` of the linked system (None: one cluster, keep today's choice).
    A PlatformError stops the caller before it acts. An unreadable system repo leaves the choice as it was."""
    import envcluster
    if explicit:
        return explicit
    me = _slug(repo)
    for slug in apps:
        for a in _app_dirs(slug, repo, retry=False)[0] or []:
            m = model.load_remote(a, lambda p, slug=slug: _read(slug, p, repo))
            if m.find_component(me, service) is not None:
                return envcluster.env_context(repo, m, env, None)
    return None


def liveness_probe(repo: Path) -> str | None:
    """The shape's liveness path from shapes.yml, for the reachability check."""
    try:
        import shapecmd
        shape = shapecmd.route(repo)["shape"]
        entry = next(s for s in core.registry.load() if s["id"] == shape)
        return ((entry.get("runtime") or {}).get("probes") or {}).get("liveness")
    except (PlatformError, StopIteration, KeyError):
        return None


# ---------------- the issue (spec 088's convention) ----------------

def issue_draft(result: SmokeResult, *, service_slug: str, spec_id: str | None, image: str | None, run_id: str | None,
                shape: str) -> autoissue.Draft:
    failing = sorted(result.failing)
    details = (f"- spec: {spec_id or 'none'}\n- image: {image or 'unknown'}\n- environment: {result.env}\n"
               f"- base URL: {result.base_url}\n- failure class: {result.failure_class or 'unknown'}\n- failing tests:\n" + "\n".join(f"  - {i}" for i in failing))
    return autoissue.Draft(
        kind="smoke", signature=autoissue.signature("smoke", service_slug, result.env, "\n".join(failing)),
        reason=f"Smoke red in {result.env}: " + ", ".join(failing), command="cplat component ship deploy", phase="deploy",
        evidence="\n".join(result.tail.splitlines()[-TAIL_LINES:]), run_id=run_id, shape=shape, repo=service_slug, names={},
        sections=[("Smoke", details)])


def file_issue(result: SmokeResult, **draft_kw) -> autoissue.Outcome:
    """File or +1 the smoke issue in the service repo. Never raises."""
    sig = ""
    try:
        draft = issue_draft(result, **draft_kw)
        sig = draft.signature
        return autoissue.file(draft, run_id=draft_kw.get("run_id"))
    except Exception as e:  # noqa: BLE001  (a filing never changes the run)
        return autoissue.Outcome("pending", sig, None, None, [f"issue: not filed: {type(e).__name__}: {e}"])


# ---------------- CLI ----------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cplat instance verify")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="run the repo's smoke tests against an environment")
    p.add_argument("--repo", default=".")
    p.add_argument("env_pos", nargs="?", metavar="ENV", help="the environment to verify (default dev)")
    p.add_argument("--env")
    p.add_argument("--base-url")
    p.add_argument("--spec")
    p.add_argument("--timeout", type=float, default=LIMIT_S)
    p.add_argument("--no-retry", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--context", help="kube context of the environment's cluster (default: from the settings or the linked system)")
    ns = ap.parse_args(argv)
    ns.env = ns.env_pos or ns.env or "dev"
    repo = Path(ns.repo).resolve()
    sp = specmod.find(repo, ns.spec) if ns.spec else None
    acs = sp.smoke_acs() if sp else []
    url, why = ns.base_url, None
    import ship
    env_context_for(repo, ship.deploy_targets(repo), ship.service_name(repo), ns.env, ns.context)  # spec 201: stops before any call
    if not url:
        apps = ship.deploy_targets(repo)
        url, why = dev_url(repo, apps, ship.service_name(repo), env=ns.env) if apps else (None, "the repo is not linked to a system repo")
    if not url and is_skip(why):
        if ns.json:
            print(json.dumps({"smoke": skipped(ns.env, why or "", acs).section(), "tests": [], "staging": []}, indent=2))
        else:
            print(why)
        return 0
    if url:
        res = run_smoke(repo, url, env=ns.env, spec=sp, timeout=ns.timeout, retry=not ns.no_retry, probe=liveness_probe(repo))
    else:
        res = not_run(ns.env, why or "no URL", acs)
    follow: list[str] = []
    # a URL the user named may be any build: not evidence for the pin. A run that reached the recipe is recorded, also when it
    # found no read-only test outside dev (#474), so the prod evidence says why staging checked nothing.
    if (res.outcome != "not-run" or res.base_url) and not ns.base_url:
        import ship
        apps = ship.deploy_targets(repo)
        try:
            image = pinned_image(repo, apps, ship.service_name(repo), ns.env) if apps else None
        except Exception:  # noqa: BLE001  (an unreadable pin only leaves the record without an image)
            image = None
        rid = record(repo, res, image, sp.id if sp else None)
        if ns.env == "dev" and res.ok and apps:
            follow = follow_staging(repo, apps, ship.service_name(repo), res, image, rid)
    if ns.json:
        print(json.dumps({"smoke": res.section(), "tests": res.tests, "staging": follow}, indent=2))
    else:
        print("\n".join([*res.lines(), *follow]))
    return {"passed": 0, "passed-on-retry": 0, "red": 1, "timed-out": 1}.get(res.outcome, 3)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
