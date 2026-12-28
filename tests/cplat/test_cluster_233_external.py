"""Spec 233 acceptance tests, operators and the secret store provided outside the cluster repo: the external form and its errors
(AC-233.1), check and the stated version (AC-233.2), the external secret store (AC-233.3), bootstrap (AC-233.4), switching a running
operator (AC-233.5) and a repo that declares nothing external (AC-233.7).

Contract: docs/specs/233-.../design.md ("Contract"). A cluster repo is a shared Copier render of templates/cluster-gitops
(cluster_fixtures); `cluster.yaml` and `clusters/<c>/cluster.yaml` are written per test and the repo's own scripts run like
`devbox run render|check|bootstrap`. Promotion, update and the docs are in test_cluster_233_promote_docs.py."""
import importlib.util
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

from cluster_fixtures import NAME, ORG, base, cluster_repo, docs, platform_module, render, render_ok, rendered, script, stubs, sys_doc, system_repo
from support_201 import HOME, LOCAL, fails, multi, pin_release, run_render, setup, split_doc, split_repo, stdout_lines, tree

CPG, ES = "cloudnative-pg", "external-secrets"
STORE = {"name": "platform-secrets", "external": True}
ALPHA = f"{ORG}/alpha-gitops"
CTX = "my-ctx"


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    r = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch, extra=("k3d", "docker", "helm", "curl"))
    (r / ".platform-version").write_text("platform: 6.0.0\n")
    return r, s


def ext(version: str) -> dict:
    return {"external": version}


def allowed() -> str:
    return ", ".join(sorted([*platform_module("render_233_names").OPERATORS, "lgtm"]))


def pin(repo, op: str) -> str:
    """The chart version the repo's own versions table pins (what check compares with)."""
    spec = importlib.util.spec_from_file_location("sr_233_pin", repo / "scripts" / "system_render.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sr_233_pin"] = mod
    spec.loader.exec_module(mod)
    return mod.OPERATORS[op]["chart_version"].removeprefix("v")


def bump(version: str, part: str) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    return {"patch": f"{major}.{minor}.{patch + 1}", "minor": f"{major}.{minor + 1}.{patch}", "major": f"{major + 1}.{minor}.{patch}"}[part]


def check(repo):
    p = script(repo, "check.py")
    return p, p.stdout + p.stderr


def kinds(files: dict[str, str]) -> list[str]:
    out = []
    for text in files.values():
        out += [d.get("kind") for d in docs(text) if isinstance(d, dict)]
    return out


# ---------------- AC-233.1: the external form ----------------

def test_ac_233_1_a_shared_external_operator_renders_no_application_and_prints_its_line(repo):  # AC-233.1
    doc = base(operators=["kyverno", {CPG: ext("0.29.1")}])
    p = render(repo, doc)
    assert p.returncode == 0, p.stdout + p.stderr
    out = rendered(repo)
    assert "rendered/operators/kyverno.yaml" in out
    assert "rendered/operators/cloudnative-pg.yaml" not in out
    assert not [k for k, v in out.items() if "operator-cloudnative-pg" in v], "no application and no kustomization entry for it"
    assert "EXCEPTION: operators.cloudnative-pg: external 0.29.1 (cluster.yaml)" in stdout_lines(p)


def test_ac_233_1_an_exception_external_operator_leaves_the_other_cluster_unchanged(repo):  # AC-233.1
    doc = multi(operators=["kyverno", CPG])
    first = run_render(repo, doc)
    assert first.returncode == 0, first.stdout + first.stderr
    local_before, home_before = tree(repo, LOCAL), tree(repo, HOME)
    assert f"rendered/{HOME}/operators/cloudnative-pg.yaml" in home_before
    p = run_render(repo, doc, {HOME: {"operators": {CPG: ext("0.29.1")}}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert tree(repo, LOCAL) == local_before
    home = tree(repo, HOME)
    assert f"rendered/{HOME}/operators/kyverno.yaml" in home
    assert f"rendered/{HOME}/operators/cloudnative-pg.yaml" not in home
    assert not [k for k, v in home.items() if "operator-cloudnative-pg" in v]
    assert f"EXCEPTION: cluster {HOME}: operators.{CPG}: external 0.29.1 (shared: true)" in stdout_lines(p)


@pytest.mark.parametrize("shared_doc, shared_text", [
    ([CPG], "true"), (["kyverno"], "false"), ([{CPG: ext("0.28.0")}], "external 0.28.0")])
def test_ac_233_1_the_exception_line_names_the_shared_value(repo, shared_doc, shared_text):  # AC-233.1
    p = run_render(repo, multi(operators=shared_doc), {HOME: {"operators": {CPG: ext("0.29.1")}}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"EXCEPTION: cluster {HOME}: operators.{CPG}: external 0.29.1 (shared: {shared_text})" in stdout_lines(p)


def test_ac_233_1_check_prints_the_same_exception_lines(world):  # AC-233.1
    repo, _ = world
    setup(repo, multi(operators=["kyverno", {ES: ext(pin(repo, ES))}]), {HOME: {"operators": {CPG: ext(pin(repo, CPG))}}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 0, out
    lines = stdout_lines(p)
    assert f"EXCEPTION: operators.{ES}: external {pin(repo, ES)} (cluster.yaml)" in lines
    assert f"EXCEPTION: cluster {HOME}: operators.{CPG}: external {pin(repo, CPG)} (shared: false)" in lines
    first_cluster_line = min(i for i, ln in enumerate(lines) if ln.startswith(f"EXCEPTION: cluster {HOME}"))
    assert lines.index(f"EXCEPTION: operators.{ES}: external {pin(repo, ES)} (cluster.yaml)") < first_cluster_line, "shared lines come first"


SHARED_FAILURES = [
    ("unknown", ["kyverno", {"nope": ext("1.2.3")}], lambda: f"operators: 'nope' is not an operator (allowed: {allowed()})"),
    ("bare-number", [{CPG: {"external": 1.2}}], lambda: f"operators.{CPG}.external: '1.2' must be a version x.y.z in quotes, e.g. \"1.2.3\""),
    ("two-parts", [{CPG: ext("1.2")}], lambda: f"operators.{CPG}.external: '1.2' must be a version x.y.z in quotes, e.g. \"1.2.3\""),
    ("v-prefix", [{CPG: ext("v0.29.1")}], lambda: f"operators.{CPG}.external: 'v0.29.1' must be a version x.y.z in quotes, e.g. \"1.2.3\""),
    ("other-key", [{CPG: {"external": "0.29.1", "version": "1"}}], lambda: f"operators.{CPG}: unknown key 'version' (allowed: external)"),
    ("only-other-key", [{CPG: {"version": "0.29.1"}}], lambda: f"operators.{CPG}: unknown key 'version' (allowed: external)"),
    ("empty-mapping", [{CPG: {}}], lambda: f'operators.{CPG}: external is required ({{external: "<x.y.z>"}})'),
    ("twice", [CPG, {CPG: ext("0.29.1")}], lambda: f"operators: '{CPG}' is listed twice"),
    ("twice-external", [{CPG: ext("0.29.1")}, {CPG: ext("0.29.1")}], lambda: f"operators: '{CPG}' is listed twice"),
]


@pytest.mark.parametrize("name, operators, message", SHARED_FAILURES, ids=[c[0] for c in SHARED_FAILURES])
def test_ac_233_1_a_wrong_shared_entry_fails_naming_the_file_and_the_entry(repo, name, operators, message):  # AC-233.1
    fails(repo, base(operators=operators), message())


EXCEPTION_FAILURES = [
    ("unknown", {"nope": ext("1.2.3")}, lambda: f"operators.nope: 'nope' is not an operator (allowed: {allowed()})"),
    ("bare-number", {CPG: {"external": 1.2}}, lambda: f"operators.{CPG}.external: '1.2' must be a version x.y.z in quotes, e.g. \"1.2.3\""),
    ("three-parts-plus", {CPG: ext("1.2.3.4")}, lambda: f"operators.{CPG}.external: '1.2.3.4' must be a version x.y.z in quotes, e.g. \"1.2.3\""),
    ("other-key", {CPG: {"external": "0.29.1", "pin": "x"}}, lambda: f"operators.{CPG}: unknown key 'pin' (allowed: external)"),
]


@pytest.mark.parametrize("name, exc, message", EXCEPTION_FAILURES, ids=[c[0] for c in EXCEPTION_FAILURES])
def test_ac_233_1_a_wrong_exception_fails_naming_the_exception_file_and_the_entry(repo, name, exc, message):  # AC-233.1
    fails(repo, multi(operators=[CPG]), message(), file=f"clusters/{HOME}/cluster.yaml", exceptions={HOME: {"operators": exc}})


def test_ac_233_1_an_exception_repeating_the_shared_external_entry_fails(repo):  # AC-233.1
    fails(repo, multi(operators=[{CPG: ext("0.29.1")}]),
          f"operators.{CPG}: external 0.29.1 is the shared value (cluster.yaml operators); remove it",
          file=f"clusters/{HOME}/cluster.yaml", exceptions={HOME: {"operators": {CPG: ext("0.29.1")}}})


def test_ac_233_1_an_exception_may_state_another_version_than_the_shared_entry(repo):  # AC-233.1
    p = run_render(repo, multi(operators=[{CPG: ext("0.28.0")}]), {HOME: {"operators": {CPG: ext("0.29.1")}}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"rendered/{HOME}/operators/cloudnative-pg.yaml" not in rendered(repo)


def test_ac_233_1_effective_reports_the_external_state_and_leaves_operators_the_rendered_ones(repo):  # AC-233.1
    setup(repo, multi(operators=["kyverno", {CPG: ext("0.29.1")}]), {HOME: {"operators": {ES: ext("2.12.0")}}})
    p = script(repo, "render.py", "--effective")
    assert p.returncode == 0, p.stdout + p.stderr
    eff = json.loads(p.stdout)
    by = {c["name"]: c for c in eff["clusters"]}
    assert eff["external_lines"] == [f"operators.{CPG}: external 0.29.1 (cluster.yaml)"]
    assert by[LOCAL]["operators"] == ["kyverno"] and by[LOCAL]["external"] == {CPG: "0.29.1"}
    assert by[HOME]["operators"] == ["kyverno"] and by[HOME]["external"] == {CPG: "0.29.1", ES: "2.12.0"}


# ---------------- AC-233.2: check and the stated version ----------------

def test_ac_233_2_a_system_needing_an_external_operator_is_accepted_and_an_equal_version_prints_nothing(world):  # AC-233.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", db_resource=True))
    render_ok(repo, base(operators=[{CPG: ext(pin(repo, CPG))}], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert "does not install" not in out and "does not list" not in out
    assert "WARNING" not in out and "ERROR" not in out and "outside this repo" not in out, out


def test_ac_233_2_an_exception_external_operator_is_accepted_for_a_system_on_that_cluster(world):  # AC-233.2
    repo, s = world
    envs = {e: HOME for e in ("dev", "staging", "prod")}
    split_repo(s["fixtures"], split_doc("alpha", envs, db_resource=True), ALPHA)
    setup(repo, multi(operators=["kyverno", CPG], systems={"alpha": {"repo": ALPHA, "environments": envs}}),
          {HOME: {"operators": {CPG: ext(pin(repo, CPG))}}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 0, out
    assert "does not install" not in out and "does not list" not in out and "ERROR" not in out, out


def test_ac_233_2_a_patch_difference_warns_and_exits_0(world):  # AC-233.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", db_resource=True))
    stated = bump(pin(repo, CPG), "patch")
    render_ok(repo, base(operators=[{CPG: ext(stated)}], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert f"WARNING: cluster {NAME}: operator {CPG} runs {stated} outside this repo, the platform pins {pin(repo, CPG)}" in out
    assert "ERROR" not in out and "does not install" not in out


@pytest.mark.parametrize("part", ["minor", "major"])
def test_ac_233_2_a_minor_or_major_difference_is_an_error_and_exits_1(world, part):  # AC-233.2
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", db_resource=True))
    stated = bump(pin(repo, CPG), part)
    render_ok(repo, base(operators=[{CPG: ext(stated)}], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 1, out
    assert f"ERROR: cluster {NAME}: operator {CPG} runs {stated} outside this repo, the platform pins {pin(repo, CPG)}" in out
    assert "WARNING: cluster" not in out and re.search(r"^FAILED: 1 problem\(s\)$", out, re.M), out
    assert "does not install" not in out


def test_ac_233_2_the_version_is_checked_in_a_repo_without_systems_too(world):  # AC-233.2
    repo, _ = world
    stated = bump(pin(repo, CPG), "minor")
    render_ok(repo, base(operators=[{CPG: ext(stated)}]))
    p, out = check(repo)
    assert p.returncode == 1 and f"ERROR: cluster {NAME}: operator {CPG} runs {stated} outside this repo" in out, out


def table(version: str) -> str:
    return ("OPERATORS = {'cloudnative-pg': {'chart': 'cloudnative-pg', 'chart_version': '%s', 'operator_version': '1.0.0', 'crd': 'clusters.postgresql.cnpg.io'}}\n"
            % version)


def keep_old_table(repo, version: str) -> None:
    pin_release(repo)
    (repo / ".platform" / "releases" / "4.12.0" / "system_render.py").write_text(table(version))


def test_ac_233_2_a_cluster_behind_is_compared_with_the_table_of_its_own_release(world):  # AC-233.2
    repo, _ = world
    old = "0.28.0"
    assert pin(repo, CPG) != old
    setup(repo, multi(operators=["kyverno"]), {HOME: {"operators": {CPG: ext(old)}}})
    keep_old_table(repo, old)
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 0 and "WARNING" not in out and "ERROR" not in out, out
    # a patch difference warns, a minor difference fails, both against the kept table
    setup(repo, multi(operators=["kyverno"]), {HOME: {"operators": {CPG: ext(bump(old, "patch"))}}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 0 and f"WARNING: cluster {HOME}: operator {CPG} runs {bump(old, 'patch')} outside this repo, the platform pins {old}" in out, out
    setup(repo, multi(operators=["kyverno"]), {HOME: {"operators": {CPG: ext(pin(repo, CPG))}}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 1 and f"ERROR: cluster {HOME}: operator {CPG} runs {pin(repo, CPG)} outside this repo, the platform pins {old}" in out, out


def test_ac_233_2_an_unreadable_table_of_a_behind_cluster_is_one_error(world):  # AC-233.2
    repo, _ = world
    setup(repo, multi(operators=["kyverno"]), {HOME: {"operators": {CPG: ext("0.28.0")}}})
    pin_release(repo)
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 1, out
    assert f"ERROR: cluster {HOME}: the versions table of platform 4.12.0 is unreadable (.platform/releases/4.12.0/system_render.py)" in out


# ---------------- AC-233.3: the external secret store ----------------

def store_files(out: dict[str, str]) -> list[str]:
    return [k for k in out if k.endswith("secret-store.yaml")]


def test_ac_233_3_an_external_store_renders_no_cluster_secret_store(repo):  # AC-233.3
    p = render(repo, base(operators=[ES], secretStore=STORE))
    assert p.returncode == 0, p.stdout + p.stderr
    out = rendered(repo)
    assert "rendered/operators/external-secrets.yaml" in out
    assert not store_files(out) and "ClusterSecretStore" not in kinds(out)
    assert not [k for k, v in out.items() if "secret-store" in v], "the kustomization names no store file"
    assert "EXCEPTION: secretStore: platform-secrets, external (cluster.yaml)" in stdout_lines(p)


def test_ac_233_3_an_external_store_with_an_external_secrets_operator_renders_neither(repo):  # AC-233.3
    p = render(repo, base(operators=[{ES: ext("2.12.0")}], secretStore=STORE))
    assert p.returncode == 0, p.stdout + p.stderr
    out = rendered(repo)
    assert "rendered/operators/external-secrets.yaml" not in out and not store_files(out) and "ClusterSecretStore" not in kinds(out)


def test_ac_233_3_an_external_operator_without_an_external_store_still_renders_the_store(repo):  # AC-233.3
    p = render(repo, base(operators=[{ES: ext("2.12.0")}]))
    assert p.returncode == 0, p.stdout + p.stderr
    out = rendered(repo)
    assert "rendered/operators/external-secrets.yaml" not in out
    assert store_files(out) == ["rendered/operators/secret-store.yaml"]
    stores = [d for d in docs(out["rendered/operators/secret-store.yaml"]) if d["kind"] == "ClusterSecretStore"]
    assert [d["metadata"]["name"] for d in stores] == ["platform-secrets"]


def test_ac_233_3_an_exception_store_is_external_on_that_cluster_only(repo):  # AC-233.3
    doc = multi(operators=[ES])
    run_render(repo, doc)
    local_before = tree(repo, LOCAL)
    assert f"rendered/{HOME}/operators/secret-store.yaml" in tree(repo, HOME)
    p = run_render(repo, doc, {HOME: {"secretStore": STORE}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert tree(repo, LOCAL) == local_before and f"rendered/{LOCAL}/operators/secret-store.yaml" in local_before
    home = tree(repo, HOME)
    assert not store_files(home) and "ClusterSecretStore" not in kinds(home) and f"rendered/{HOME}/operators/external-secrets.yaml" in home


def test_ac_233_3_check_names_the_external_store_the_systems_read_from(world):  # AC-233.3
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", secrets=True))
    render_ok(repo, base(operators=[{ES: ext(pin(repo, ES))}], secretStore=STORE, systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    oks = [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")]
    assert len(oks) == 1 and f"reads secrets from platform-secrets on {NAME} (outside this repo)" in oks[0], out
    assert "does not install" not in out and "does not list" not in out


def test_ac_233_3_check_names_a_store_declared_in_the_exception_file(world):  # AC-233.3
    repo, s = world
    envs = {e: HOME for e in ("dev", "staging", "prod")}
    split_repo(s["fixtures"], split_doc("alpha", envs, secrets=True), ALPHA)
    setup(repo, multi(operators=[{ES: ext(pin(repo, ES))}], systems={"alpha": {"repo": ALPHA, "environments": envs}}),
          {HOME: {"secretStore": STORE}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 0, out
    oks = [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")]
    assert len(oks) == 1 and f"reads secrets from platform-secrets on {HOME} (outside this repo)" in oks[0], out
    assert "does not install" not in out and "does not list" not in out


SHARED_STORE_FAILURES = [
    ("provider", [ES], {"name": "platform-secrets", "external": True, "provider": {"vault": {}}},
     "secretStore: an external store has no provider (it exists outside this repo); remove provider"),
    ("name", [ES], {"name": "Bad_Name", "external": True}, "secretStore.name: 'Bad_Name' must be a lowercase DNS name"),
    ("external-false", [ES], {"name": "platform-secrets", "external": False}, "secretStore.external must be true or left out"),
    ("no-operator", [CPG], STORE, "secretStore needs external-secrets in operators"),
]


@pytest.mark.parametrize("name, operators, store, message", SHARED_STORE_FAILURES, ids=[c[0] for c in SHARED_STORE_FAILURES])
def test_ac_233_3_a_wrong_shared_external_store_fails_naming_the_file(repo, name, operators, store, message):  # AC-233.3
    fails(repo, base(operators=operators, secretStore=store), message)


def test_ac_233_3_an_exception_store_with_a_provider_fails_naming_the_exception_file(repo):  # AC-233.3
    fails(repo, multi(operators=[ES]), "secretStore: an external store has no provider (it exists outside this repo); remove provider",
          file=f"clusters/{HOME}/cluster.yaml",
          exceptions={HOME: {"secretStore": {"name": "platform-secrets", "external": True, "provider": {"vault": {}}}}})


def test_ac_233_3_an_exception_store_needs_external_secrets_on_that_cluster(repo):  # AC-233.3
    fails(repo, multi(operators=[CPG]), f"secretStore needs external-secrets installed on cluster {HOME}",
          file=f"clusters/{HOME}/cluster.yaml", exceptions={HOME: {"secretStore": STORE}})


def test_ac_233_3_effective_marks_the_store_external_without_a_provider(repo):  # AC-233.3
    render_ok(repo, base(operators=[{ES: ext("2.12.0")}], secretStore=STORE))
    eff = json.loads(script(repo, "render.py", "--effective").stdout)
    assert eff["clusters"][0]["store"]["external"] is True and eff["clusters"][0]["store"]["provider"] is None
    assert eff["clusters"][0]["store"]["name"] == "platform-secrets"


# ---------------- AC-233.4: bootstrap ----------------

def boot(repo, **env):
    e = {"KUBE_CONTEXT": CTX, "REPO_TOKEN": "tok-123", **env}
    base_env = {k: v for k, v in os.environ.items() if k not in ("KUBE_CONTEXT", "REPO_TOKEN", "KUBE_NO_CRD")}
    return subprocess.run(["bash", "scripts/bootstrap.sh"], cwd=repo, capture_output=True, text=True, env={**base_env, **e})


def kube(s) -> list[str]:
    return [ln for ln in s["kube_log"].read_text().splitlines() if ln.startswith("kubectl ")]


def first(lines, needle):
    for i, ln in enumerate(lines):
        if needle in ln:
            return i
    raise AssertionError(f"{needle!r} not in {lines}")


MUTATING = re.compile(r"\b(apply|patch|delete|replace|create|label|annotate|edit|scale|rollout)\b")
EXTERNAL_NAMES = ("cloudnative-pg", "cnpg", "external-secrets", "secret-store", "platform-secrets", "clusters.postgresql.cnpg.io")


def test_ac_233_4_crds_lists_external_operators_after_the_rendered_ones(repo):  # AC-233.4
    render_ok(repo, base(operators=["kyverno", {CPG: ext("0.29.1")}, {ES: ext("2.12.0")}]))
    ops = platform_module("render_233_crds").OPERATORS
    assert script(repo, "render.py", "--crds", NAME).stdout.splitlines() == [
        f"kyverno {ops['kyverno']['crd']}", f"cloudnative-pg {ops['cloudnative-pg']['crd']} external",
        f"external-secrets {ops['external-secrets']['crd']} external"]


def test_ac_233_4_bootstrap_touches_no_external_operator_or_store_and_checks_each_crd_once(world):  # AC-233.4
    repo, s = world
    render_ok(repo, base(operators=["kyverno", {CPG: ext("0.29.1")}, {ES: ext("2.12.0")}], secretStore=STORE))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    log = kube(s)
    for ln in log:
        args = ln.split(" <<", 1)[0]
        if MUTATING.search(args):
            assert not [n for n in EXTERNAL_NAMES if n in args], f"an external resource is changed: {ln}"
    assert not [ln for ln in log if MUTATING.search(ln.split(" <<", 1)[0]) and "crd" in ln.split()], "no CRD is applied, patched or deleted"
    for crd in ("clusters.postgresql.cnpg.io", "clustersecretstores.external-secrets.io"):
        assert len([ln for ln in log if f"get crd {crd}" in ln]) == 1, log
    assert "Found the CRD clusters.postgresql.cnpg.io (operator cloudnative-pg, installed outside this repo)" in p.stdout
    assert "Found the CRD clustersecretstores.external-secrets.io (operator external-secrets, installed outside this repo)" in p.stdout


def test_ac_233_4_the_rendered_operators_are_still_applied_and_waited_for_before_the_systems(world):  # AC-233.4
    repo, s = world
    render_ok(repo, base(operators=["kyverno", {CPG: ext("0.29.1")}]))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    log = kube(s)
    ops = first(log, "rendered/operators-root.yaml")
    crd = platform_module("render_233_wait").OPERATORS["kyverno"]["crd"]
    waited = first(log, f"get crd {crd}")
    assert ops < waited < first(log, "rendered/systems-root.yaml"), log
    assert f"Waiting for the CRD {crd}" in p.stdout
    assert "Waiting for the CRD clusters.postgresql.cnpg.io" not in p.stdout


def test_ac_233_4_a_missing_external_crd_stops_before_the_systems_root_with_one_line(world):  # AC-233.4
    repo, s = world
    render_ok(repo, base(operators=[{CPG: ext("0.29.1")}]))
    p = boot(repo, KUBE_NO_CRD="1")
    assert p.returncode == 1, p.stdout + p.stderr
    errors = [ln for ln in p.stderr.splitlines() if ln.startswith("ERROR:")]
    assert len(errors) == 1, p.stderr
    crd = platform_module("render_233_wait").OPERATORS[CPG]["crd"]
    assert crd == "clusters.postgresql.cnpg.io"
    assert "cloudnative-pg" in errors[0] and crd in errors[0] and "installed outside this repo" in errors[0] and CTX in errors[0]
    log = kube(s)
    assert not [ln for ln in log if "systems-root.yaml" in ln], "the systems root is never applied"
    assert len([ln for ln in log if "get crd clusters.postgresql.cnpg.io" in ln]) == 1, "checked once, without waiting"


# ---------------- AC-233.5: switching a running operator ----------------

def test_ac_233_5_declaring_a_rendered_operator_external_deletes_only_its_application_and_prints_unmanaged(repo):  # AC-233.5
    render_ok(repo, base(operators=["kyverno", CPG]))
    before = rendered(repo)
    p = render(repo, base(operators=["kyverno", {CPG: ext("0.29.1")}]))
    assert p.returncode == 0, p.stdout + p.stderr
    after = rendered(repo)
    assert f"UNMANAGED: {NAME} operator-{CPG}: its resources stay in the cluster, now provided outside this repo" in stdout_lines(p)
    assert set(before) - set(after) == {"rendered/operators/cloudnative-pg.yaml"}, "only the application object goes"
    assert after["rendered/operators/kyverno.yaml"] == before["rendered/operators/kyverno.yaml"]
    assert "finalizers" not in before["rendered/operators/cloudnative-pg.yaml"], "deleting the application cascades to nothing"


def test_ac_233_5_an_operator_that_was_never_rendered_prints_no_unmanaged_line(repo):  # AC-233.5
    render_ok(repo, base(operators=["kyverno"]))
    p = render(repo, base(operators=["kyverno", {CPG: ext("0.29.1")}]))
    assert p.returncode == 0 and not [ln for ln in stdout_lines(p) if ln.startswith("UNMANAGED: ")], p.stdout


def test_ac_233_5_declaring_an_external_operator_rendered_again_warns_and_exits_0(repo):  # AC-233.5
    render_ok(repo, base(operators=["kyverno", {CPG: ext("0.29.1")}]))
    p = render(repo, base(operators=["kyverno", CPG]))
    assert p.returncode == 0, p.stdout + p.stderr
    assert (f"WARNING: {NAME}: operator-{CPG} will be installed by Argo CD; remove the installation outside this repo first "
            "(see the cluster guide)") in stdout_lines(p)
    assert "rendered/operators/cloudnative-pg.yaml" in rendered(repo)


def test_ac_233_5_the_per_cluster_switch_names_the_cluster(repo):  # AC-233.5
    doc = multi(operators=["kyverno", CPG])
    run_render(repo, doc)
    p = run_render(repo, doc, {HOME: {"operators": {CPG: ext("0.29.1")}}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"UNMANAGED: {HOME} operator-{CPG}: its resources stay in the cluster, now provided outside this repo" in stdout_lines(p)
    assert not [ln for ln in stdout_lines(p) if ln.startswith("UNMANAGED:") and f" {LOCAL} " in ln]


# ---------------- AC-233.3 / AC-233.6 renderer side: a cluster behind renders by its kept renderer ----------------

KEPT_OLD = '''import json, os, sys
spec = json.load(sys.stdin)
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "stdin.json"), "w") as f:
    json.dump(spec, f)
t = spec["tree"]
files = {t + "/operators-root.yaml": "# root\\n", t + "/systems-root.yaml": "# systems\\n"}
res = ["operators-root.yaml", "systems-root.yaml"]
for op in spec["operators"]:
    files[t + "/operators/" + op + ".yaml"] = "kind: Application\\nmetadata:\\n  name: operator-" + op + "\\n"
    res.append("operators/" + op + ".yaml")
if "external-secrets" in spec["operators"]:
    files[t + "/operators/secret-store.yaml"] = "kind: ClusterSecretStore\\nmetadata:\\n  name: old-store\\n"
    res.append("operators/secret-store.yaml")
if not spec["operators"] and "external-secrets" not in spec["operators"]:
    files[t + "/operators/.gitkeep"] = ""
files[t + "/systems/.gitkeep"] = ""
files[t + "/kustomization.yaml"] = "apiVersion: kustomize.config.k8s.io/v1beta1\\nkind: Kustomization\\nresources:\\n" + "".join("- " + r + "\\n" for r in res)
print(json.dumps({"files": files}))
'''


def behind(repo, exceptions, shared=("kyverno",)):
    setup(repo, multi(operators=list(shared)), {HOME: exceptions})
    pin_release(repo, kept=False)
    kept = repo / ".platform" / "releases" / "4.12.0"
    kept.mkdir(parents=True, exist_ok=True)
    (kept / "render.py").write_text(KEPT_OLD)
    p = render(repo, None)
    assert p.returncode == 0, p.stdout + p.stderr
    return json.loads((kept / "stdin.json").read_text()), tree(repo, HOME)


def kustomization(files: dict[str, str]) -> list[str]:
    return yaml.safe_load(files[f"rendered/{HOME}/kustomization.yaml"])["resources"]


def test_ac_233_6_a_cluster_behind_gets_no_application_for_an_external_operator(repo):  # AC-233.6
    spec, files = behind(repo, {"operators": {CPG: ext("0.29.1")}}, shared=("kyverno", CPG))
    assert spec["operators"] == ["kyverno"], "the kept renderer is handed the rendered operators only"
    assert f"rendered/{HOME}/operators/cloudnative-pg.yaml" not in files and "operators/cloudnative-pg.yaml" not in kustomization(files)
    assert yaml.safe_load(files[f"rendered/{HOME}/external.yaml"]) == {"operators": {CPG: "0.29.1"}}


def test_ac_233_6_a_cluster_behind_holds_no_external_store_even_with_a_rendered_external_secrets(repo):  # AC-233.6
    spec, files = behind(repo, {"secretStore": STORE}, shared=(ES,))
    assert f"rendered/{HOME}/operators/secret-store.yaml" not in files
    assert "operators/secret-store.yaml" not in kustomization(files) and f"rendered/{HOME}/operators/external-secrets.yaml" in files
    assert yaml.safe_load(files[f"rendered/{HOME}/external.yaml"]) == {"secretStore": "platform-secrets"}


def test_ac_233_3_a_cluster_behind_with_an_external_external_secrets_still_gets_the_store(repo):  # AC-233.3
    spec, files = behind(repo, {"operators": {ES: ext("2.12.0")}}, shared=(ES,))
    assert spec["operators"] == []
    assert f"rendered/{HOME}/operators/external-secrets.yaml" not in files
    store = f"rendered/{HOME}/operators/secret-store.yaml"
    assert store in files and "operators/secret-store.yaml" in kustomization(files)
    assert [d["metadata"]["name"] for d in docs(files[store]) if d["kind"] == "ClusterSecretStore"] == ["platform-secrets"]


# ---------------- AC-233.7: a repo that declares nothing external ----------------

def test_ac_233_7_nothing_declared_writes_no_external_record_and_reports_an_empty_external_state(repo):  # AC-233.7
    p = run_render(repo, multi(operators=["kyverno", CPG, ES]))
    assert p.returncode == 0, p.stdout + p.stderr
    assert not [k for k in rendered(repo) if k.endswith("external.yaml")]
    assert not [ln for ln in stdout_lines(p) if ln.startswith(("EXCEPTION", "UNMANAGED", "WARNING")) or re.search(r"\bexternal \d", ln)], p.stdout
    eff = json.loads(script(repo, "render.py", "--effective").stdout)
    assert eff.get("external_lines") == [] and all(c.get("external") == {} for c in eff["clusters"])
    assert all(c["store"].get("external") is False for c in eff["clusters"])


def test_ac_233_7_a_one_cluster_repo_renders_the_tree_it_always_did(repo):  # AC-233.7
    out = render_ok(repo, base(operators=["cloudnative-pg", ES]))
    assert {"rendered/kustomization.yaml", "rendered/operators-root.yaml", "rendered/operators/cloudnative-pg.yaml",
            "rendered/operators/external-secrets.yaml", "rendered/operators/secret-store.yaml", "rendered/systems-root.yaml"} <= set(out)
    assert not [k for k in out if k.endswith("external.yaml")], "no external record"
    ops = platform_module("render_233_same").OPERATORS
    assert render(repo, None, "--crds").stdout.splitlines() == [f"cloudnative-pg {ops['cloudnative-pg']['crd']}", f"external-secrets {ops['external-secrets']['crd']}"]
    assert [d["kind"] for d in docs(out["rendered/operators/secret-store.yaml"])].count("ClusterSecretStore") == 1
    # an unrelated external operator leaves the files of the managed ones as they were
    again = render_ok(repo, base(operators=[{CPG: ext("0.29.1")}, ES]))
    assert "rendered/operators/cloudnative-pg.yaml" not in again
    for k in ("rendered/operators/external-secrets.yaml", "rendered/operators/secret-store.yaml"):
        assert again[k] == out[k]


def test_ac_233_7_check_prints_the_ok_line_without_a_store_suffix(world):  # AC-233.7
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha", secrets=True))
    render_ok(repo, base(operators=[ES], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")] == [f"OK: alpha {ALPHA} needs: external-secrets"], out
    assert "outside this repo" not in out and not [ln for ln in out.splitlines() if "EXCEPTION" in ln or "WARNING" in ln]
    # an unrelated external operator leaves the OK line as it was
    render_ok(repo, base(operators=[ES, {CPG: ext(pin(repo, CPG))}], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")] == [f"OK: alpha {ALPHA} needs: external-secrets"], out


def test_ac_233_7_bootstrap_without_externals_waits_for_every_crd_as_before(world):  # AC-233.7
    repo, s = world
    render_ok(repo, base(operators=[CPG, ES]))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "outside this repo" not in p.stdout + p.stderr
    assert "Waiting for the CRD clusters.postgresql.cnpg.io (operator cloudnative-pg)" in p.stdout
    assert "Waiting for the CRD clustersecretstores.external-secrets.io (operator external-secrets)" in p.stdout
    # an unrelated external operator leaves the waits for the managed ones as they were
    render_ok(repo, base(operators=[{CPG: ext("0.29.1")}, ES]))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Waiting for the CRD clustersecretstores.external-secrets.io (operator external-secrets)" in p.stdout
    assert "Waiting for the CRD clusters.postgresql.cnpg.io" not in p.stdout
