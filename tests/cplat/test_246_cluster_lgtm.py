"""Spec 246 acceptance tests, the cluster repo installs LGTM and checks who needs it (AC-246.1 to AC-246.7).

Contract: docs/specs/246-.../design.md ("Contract"). A cluster repo is a shared Copier render of templates/cluster-gitops
(cluster_fixtures); `cluster.yaml` and `clusters/<c>/cluster.yaml` are written per test and the repo's own scripts run like
`devbox run render|check|bootstrap`. Doctor rows and `cluster new --operators` are in test_doctor_cluster_lgtm.py."""
import copy
import os
import re
import subprocess

import pytest
import yaml

from cluster_fixtures import NAME, ORG, base, cluster_repo, docs, platform_module, render, render_ok, rendered, script, stubs, sys_doc, system_repo
from support_201 import HOME, LOCAL, ROOT, fails, multi, run_render, setup, split_doc, split_repo, stdout_lines, tree

LGTM = "lgtm"
ALPHA = f"{ORG}/alpha-gitops"
CTX = "my-ctx"
EXTRA = ("k3d", "docker", "helm", "curl")
OBS = {"ui": "lgtm"}


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


@pytest.fixture()
def world(shared_renders, tmp_path, monkeypatch):
    r = cluster_repo(shared_renders, tmp_path)
    s = stubs(tmp_path, monkeypatch, extra=EXTRA)
    (r / ".platform-version").write_text("platform: 6.0.0\n")
    return r, s


def ext(version: str) -> dict:
    return {"external": version}


def sysmod():
    return platform_module("render_246")


def allowed() -> str:
    return ", ".join(sorted([*sysmod().OPERATORS, LGTM]))


def pin() -> str:
    """The tag of the platform's pinned LGTM image."""
    return sysmod().LGTM_IMAGE.split("@")[0].rsplit(":", 1)[-1]


def bump(version: str, part: str) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    return {"patch": f"{major}.{minor}.{patch + 1}", "minor": f"{major}.{minor + 1}.{patch}", "major": f"{major + 1}.{minor}.{patch}"}[part]


def lgtm_doc(name: str, obs: dict[str, dict | None]) -> dict:
    """A system whose environments carry the given `observability` blocks (None: no block)."""
    doc = sys_doc(name)
    for env, block in obs.items():
        if block is not None:
            doc["environments"][env]["observability"] = block
    return doc


def check(repo):
    p = script(repo, "check.py")
    return p, p.stdout + p.stderr


def files_of(out: dict[str, str], prefix: str) -> dict[str, str]:
    return {k: v for k, v in out.items() if k.startswith(prefix)}


def lgtm_files(out: dict[str, str]) -> list[str]:
    return [k for k in out if "operators/lgtm" in k]


def apps_named(out: dict[str, str], name: str) -> list[dict]:
    return [d for text in out.values() for d in docs(text) if isinstance(d, dict) and d.get("kind") == "Application"
            and d["metadata"]["name"] == name]


# ---------------- AC-246.1: the cluster repo renders LGTM ----------------

def test_ac_246_1_a_listed_lgtm_renders_one_application_in_the_operators_root(repo):  # AC-246.1
    out = render_ok(repo, base(operators=["kyverno", LGTM]))
    assert "rendered/operators/lgtm.yaml" in out
    found = apps_named(out, "operator-lgtm")
    assert len(found) == 1
    app = found[0]
    assert app["metadata"]["namespace"] == "argocd"
    assert "finalizers" not in app["metadata"]
    src = app["spec"]["source"]
    assert src["repoURL"] == f"https://github.com/{ORG}/{NAME}" and src["targetRevision"] == "main"
    assert src["path"] == "rendered/operators/lgtm"
    assert app["spec"]["destination"]["namespace"] == "observability"
    assert {"CreateNamespace=true", "ServerSideApply=true"} <= set(app["spec"]["syncPolicy"]["syncOptions"])


def test_ac_246_1_the_manifests_are_the_system_renders_stack(repo):  # AC-246.1
    out = render_ok(repo, base(operators=[LGTM]))
    mod = sysmod()
    want = mod.lgtm_manifests()
    got = files_of(out, "rendered/operators/lgtm/")
    assert sorted(got) == sorted(f"rendered/operators/lgtm/{f}" for f in want)
    for fname, doc in want.items():
        assert yaml.safe_load(got[f"rendered/operators/lgtm/{fname}"]) == doc
    dep = yaml.safe_load(got["rendered/operators/lgtm/deployment.yaml"])
    assert dep["kind"] == "Deployment" and dep["metadata"] == {"name": "lgtm", "namespace": "observability", "labels": {"app": "lgtm"}}
    assert dep["spec"]["template"]["spec"]["containers"][0]["image"] == mod.LGTM_IMAGE
    svc = yaml.safe_load(got["rendered/operators/lgtm/service.yaml"])
    assert svc["metadata"] == {"name": "lgtm", "namespace": "observability"}
    assert {"name": "otlp-http", "port": 4318, "targetPort": "otlp-http"} in svc["spec"]["ports"]
    route = yaml.safe_load(got["rendered/operators/lgtm/route.yaml"])
    assert route["kind"] == "HTTPRoute" and route["metadata"] == {"name": "grafana", "namespace": "observability"}
    assert route["spec"]["hostnames"] == ["grafana.localhost"]
    gw = mod.DEFAULT_GATEWAY
    assert [(r["name"], r["namespace"]) for r in route["spec"]["parentRefs"]] == [(gw["name"], gw["namespace"])], "the shared Gateway"


def test_ac_246_1_names_match_a_system_repos_application_so_a_takeover_happens_in_place(repo):  # AC-246.1
    out = render_ok(repo, base(operators=[LGTM]))
    mod = sysmod()
    theirs = mod.lgtm_application("https://example/x", "https://kubernetes.default.svc")
    mine = apps_named(out, "operator-lgtm")[0]
    for app in (theirs, mine):
        app["spec"]["source"] = {}
        app["spec"]["destination"].pop("server", None)
    assert mine == theirs


def test_ac_246_1_the_kustomization_names_the_application_not_the_subfolder(repo):  # AC-246.1
    out = render_ok(repo, base(operators=["kyverno", LGTM]))
    kust = yaml.safe_load(out["rendered/kustomization.yaml"])
    res = kust["resources"]
    assert "operators/lgtm.yaml" in res and "operators/kyverno.yaml" in res
    assert res.index("operators/kyverno.yaml") < res.index("operators/lgtm.yaml"), "the operator's position in the list"
    assert not [r for r in res if r.startswith("operators/lgtm/")]


def test_ac_246_1_an_exception_lists_lgtm_for_one_cluster_only(repo):  # AC-246.1
    doc = multi(operators=["kyverno"])
    first = run_render(repo, doc)
    assert first.returncode == 0, first.stdout + first.stderr
    local_before = tree(repo, LOCAL)
    p = run_render(repo, doc, {HOME: {"operators": {LGTM: True}}})
    assert p.returncode == 0, p.stdout + p.stderr
    home = tree(repo, HOME)
    assert f"rendered/{HOME}/operators/lgtm.yaml" in home
    assert f"rendered/{HOME}/operators/lgtm/deployment.yaml" in home
    assert yaml.safe_load(home[f"rendered/{HOME}/operators/lgtm.yaml"])["spec"]["source"]["path"] == f"rendered/{HOME}/operators/lgtm"
    assert tree(repo, LOCAL) == local_before and not lgtm_files(local_before)


def test_ac_246_1_an_exception_may_turn_a_shared_lgtm_off(repo):  # AC-246.1
    p = run_render(repo, multi(operators=[LGTM]), {HOME: {"operators": {LGTM: False}}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"rendered/{LOCAL}/operators/lgtm.yaml" in tree(repo, LOCAL)
    assert not lgtm_files(tree(repo, HOME)) and not apps_named(tree(repo, HOME), "operator-lgtm")


def test_ac_246_1_without_lgtm_no_application_and_no_file(repo):  # AC-246.1
    assert apps_named(render_ok(repo, base(operators=["kyverno", LGTM])), "operator-lgtm"), "listed: rendered"
    out = render_ok(repo, base(operators=["kyverno"]))
    assert not lgtm_files(out) and not apps_named(out, "operator-lgtm"), "unlisted again: nothing left"


def test_ac_246_1_the_unknown_operator_error_lists_lgtm_among_the_allowed_names(repo):  # AC-246.1
    fails(repo, base(operators=["kyverno", "nope"]), f"operators: 'nope' is not an operator (allowed: {allowed()})")
    assert "kyverno, lgtm, metrics-server" in allowed()


def test_ac_246_1_an_unknown_exception_error_lists_lgtm_too(repo):  # AC-246.1
    fails(repo, multi(operators=["kyverno"]), f"operators.nope: 'nope' is not an operator (allowed: {allowed()})",
          file=f"clusters/{HOME}/cluster.yaml", exceptions={HOME: {"operators": {"nope": True}}})


# ---------------- AC-246.2: bootstrap and cluster-up ----------------

def test_ac_246_2_crds_never_lists_lgtm(repo):  # AC-246.2
    render_ok(repo, base(operators=["kyverno", LGTM]))
    ops = sysmod().OPERATORS
    assert script(repo, "render.py", "--crds", NAME).stdout.splitlines() == [f"kyverno {ops['kyverno']['crd']}"]


def boot(repo, **env):
    e = {"KUBE_CONTEXT": CTX, "REPO_TOKEN": "tok-123", **env}
    base_env = {k: v for k, v in os.environ.items() if k not in ("KUBE_CONTEXT", "REPO_TOKEN", "KUBE_NO_CRD")}
    return subprocess.run(["bash", "scripts/bootstrap.sh"], cwd=repo, capture_output=True, text=True, env={**base_env, **e})


def kube(s) -> list[str]:
    return [ln for ln in s["kube_log"].read_text().splitlines() if ln.startswith("kubectl ")]


def test_ac_246_2_bootstrap_applies_the_roots_and_waits_for_no_lgtm_crd(world):  # AC-246.2
    repo, s = world
    render_ok(repo, base(operators=["kyverno", LGTM]))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    log = kube(s)
    assert any("rendered/operators-root.yaml" in ln for ln in log) and any("rendered/systems-root.yaml" in ln for ln in log)
    assert [ln for ln in log if "get crd" in ln and LGTM in ln] == []
    assert len([ln for ln in log if "get crd" in ln]) == 1, "only kyverno's CRD is awaited"
    assert "operator lgtm" not in p.stdout and "CRD lgtm" not in p.stdout


def test_ac_246_2_bootstrap_with_only_lgtm_waits_for_no_crd_at_all(world):  # AC-246.2
    repo, s = world
    render_ok(repo, base(operators=[LGTM]))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    assert [ln for ln in kube(s) if "get crd" in ln] == []


def test_ac_246_2_cluster_up_installs_no_lgtm_of_its_own_argo_cd_does_through_operator_lgtm(repo):  # AC-246.2
    out = render_ok(repo, base(operators=[LGTM]))
    assert "operators/lgtm.yaml" in yaml.safe_load(out["rendered/kustomization.yaml"])["resources"], "the operators root applies operator-lgtm"
    text = (ROOT / "templates" / "cluster-gitops" / "scripts" / "cluster-up.sh").read_text()
    assert "WITH_LGTM=0" in text and "WITH_LGTM=1" not in text


# ---------------- AC-246.3 / AC-246.4: check ----------------

def test_ac_246_3_an_environment_with_ui_lgtm_on_a_cluster_without_it_fails(world):  # AC-246.3
    repo, s = world
    system_repo(s["fixtures"], ALPHA, lgtm_doc("alpha", {"dev": OBS}))
    render_ok(repo, base(operators=["kyverno"], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 1, out
    lines = [ln for ln in out.splitlines() if "needs lgtm" in ln]
    assert lines == ["ERROR: alpha (dev): needs lgtm, which cluster.yaml does not list in operators"], out


def test_ac_246_3_one_line_per_environment_that_asks_for_it(world):  # AC-246.3
    repo, s = world
    system_repo(s["fixtures"], ALPHA, lgtm_doc("alpha", {"dev": OBS, "staging": OBS}))
    render_ok(repo, base(operators=[], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 1, out
    assert [ln for ln in out.splitlines() if "needs lgtm" in ln] == [
        "ERROR: alpha (dev): needs lgtm, which cluster.yaml does not list in operators",
        "ERROR: alpha (staging): needs lgtm, which cluster.yaml does not list in operators"], out


def test_ac_246_3_with_clusters_the_line_names_the_cluster(world):  # AC-246.3
    repo, s = world
    split_repo(s["fixtures"], lgtm_doc_split({"prod": OBS}))
    setup(repo, multi(operators=[LGTM], systems={"todo": {"repo": f"{ORG}/todo-gitops", "environments": {"dev": LOCAL, "staging": LOCAL, "prod": HOME}}}),
          {HOME: {"operators": {LGTM: False}}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 1, out
    assert [ln for ln in out.splitlines() if "needs lgtm" in ln] == ["ERROR: todo (prod): needs lgtm, which cluster home does not install"], out


def lgtm_doc_split(obs: dict[str, dict | None]) -> dict:
    doc = split_doc("todo", {"dev": LOCAL, "staging": LOCAL, "prod": HOME})
    for env, block in obs.items():
        if block is not None:
            doc["environments"][env]["observability"] = copy.deepcopy(block)
    return doc


def test_ac_246_4_only_environments_with_ui_lgtm_need_it(world):  # AC-246.4
    repo, s = world
    doc = lgtm_doc("alpha", {"dev": OBS, "staging": {"exportTo": "https://otlp.example.com"}, "prod": {"ui": "none"}})
    system_repo(s["fixtures"], ALPHA, doc)
    render_ok(repo, base(operators=[], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 1, out
    assert [ln for ln in out.splitlines() if "needs lgtm" in ln] == ["ERROR: alpha (dev): needs lgtm, which cluster.yaml does not list in operators"], out


def test_ac_246_4_an_environment_without_an_observability_block_needs_nothing(world):  # AC-246.4
    repo, s = world
    system_repo(s["fixtures"], ALPHA, lgtm_doc("alpha", {"dev": OBS}))
    render_ok(repo, base(operators=[], systems={"alpha": {"repo": ALPHA}}))
    assert check(repo)[0].returncode == 1, "control: ui lgtm needs it"
    system_repo(s["fixtures"], ALPHA, lgtm_doc("alpha", {"dev": {"ui": "none"}}))
    p, out = check(repo)
    assert p.returncode == 0 and "lgtm" not in out, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")] == [f"OK: alpha {ALPHA} needs: none"], out


def test_ac_246_4_a_cluster_that_lists_lgtm_is_accepted_and_the_ok_line_names_it(world):  # AC-246.4
    repo, s = world
    system_repo(s["fixtures"], ALPHA, lgtm_doc("alpha", {"dev": OBS}))
    render_ok(repo, base(operators=[LGTM], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0 and "ERROR" not in out, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")] == [f"OK: alpha {ALPHA} needs: lgtm"], out


def test_ac_246_4_each_environment_is_checked_against_the_cluster_that_runs_it(world):  # AC-246.4
    repo, s = world
    # dev asks for lgtm on local (which lists it), prod uses exportTo on home (which does not): no error
    split_repo(s["fixtures"], lgtm_doc_split({"dev": OBS, "prod": {"exportTo": "https://otlp.example.com"}}))
    setup(repo, multi(operators=[LGTM], systems={"todo": {"repo": f"{ORG}/todo-gitops", "environments": {"dev": LOCAL, "staging": LOCAL, "prod": HOME}}}),
          {HOME: {"operators": {LGTM: False}}})
    assert script(repo, "render.py").returncode == 0
    p, out = check(repo)
    assert p.returncode == 0 and "ERROR" not in out, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: todo")] == [f"OK: todo {ORG}/todo-gitops needs: lgtm"], out


# ---------------- AC-246.5: lgtm provided outside the repo ----------------

def test_ac_246_5_an_external_lgtm_renders_nothing(repo):  # AC-246.5
    p = render(repo, base(operators=["kyverno", {LGTM: ext(pin())}]))
    assert p.returncode == 0, p.stdout + p.stderr
    out = rendered(repo)
    assert "rendered/operators/kyverno.yaml" in out
    assert not lgtm_files(out) and not apps_named(out, "operator-lgtm")
    assert not [v for k, v in out.items() if k.endswith("kustomization.yaml") and "lgtm" in v]


def test_ac_246_5_an_exception_declares_lgtm_external_on_that_cluster_only(repo):  # AC-246.5
    doc = multi(operators=[LGTM])
    p = run_render(repo, doc, {HOME: {"operators": {LGTM: ext(pin())}}})
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"rendered/{LOCAL}/operators/lgtm.yaml" in tree(repo, LOCAL)
    assert not lgtm_files(tree(repo, HOME)) and not apps_named(tree(repo, HOME), "operator-lgtm")


def test_ac_246_5_check_counts_an_external_lgtm_as_provided(world):  # AC-246.5
    repo, s = world
    system_repo(s["fixtures"], ALPHA, lgtm_doc("alpha", {"dev": OBS}))
    render_ok(repo, base(operators=[{LGTM: ext(pin())}], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert "does not install" not in out and "does not list" not in out
    assert "WARNING" not in out and "ERROR" not in out and "outside this repo" not in out, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")] == [f"OK: alpha {ALPHA} needs: lgtm"], out


def test_ac_246_5_a_patch_difference_warns_and_exits_0(world):  # AC-246.5
    repo, _ = world
    stated = bump(pin(), "patch")
    render_ok(repo, base(operators=[{LGTM: ext(stated)}]))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert f"WARNING: cluster {NAME}: operator lgtm runs {stated} outside this repo, the platform pins {pin()}" in out
    assert "ERROR" not in out


@pytest.mark.parametrize("part", ["minor", "major"])
def test_ac_246_5_a_minor_or_major_difference_is_an_error_and_exits_1(world, part):  # AC-246.5
    repo, _ = world
    stated = bump(pin(), part)
    render_ok(repo, base(operators=[{LGTM: ext(stated)}]))
    p, out = check(repo)
    assert p.returncode == 1, out
    assert f"ERROR: cluster {NAME}: operator lgtm runs {stated} outside this repo, the platform pins {pin()}" in out
    assert "WARNING: cluster" not in out


def test_ac_246_5_bootstrap_changes_nothing_and_checks_no_crd_for_an_external_lgtm(world):  # AC-246.5
    repo, s = world
    render_ok(repo, base(operators=["kyverno", {LGTM: ext(pin())}]))
    p = boot(repo)
    assert p.returncode == 0, p.stdout + p.stderr
    log = kube(s)
    mutating = re.compile(r"\b(apply|patch|delete|replace|create|label|annotate|edit|scale|rollout)\b")
    assert not [ln for ln in log if mutating.search(ln.split(" <<", 1)[0]) and ("lgtm" in ln or "observability" in ln)]
    assert len([ln for ln in log if "get crd" in ln]) == 1, "only kyverno's CRD is looked at"
    assert "lgtm" not in p.stdout.lower().replace("operator-lgtm", "")


def test_ac_246_5_crds_never_lists_an_external_lgtm(repo):  # AC-246.5
    render_ok(repo, base(operators=["kyverno", {LGTM: ext(pin())}]))
    ops = sysmod().OPERATORS
    assert script(repo, "render.py", "--crds", NAME).stdout.splitlines() == [f"kyverno {ops['kyverno']['crd']}"]


# ---------------- AC-246.6: nothing changes without lgtm (guard) ----------------

def test_ac_246_6_a_cluster_without_lgtm_renders_no_lgtm_file(repo):  # AC-246.6
    out = render_ok(repo, base(operators=["kyverno"]))
    assert not [k for k in out if "lgtm" in k] and not [v for v in out.values() if "lgtm" in v.lower()]


def test_ac_246_6_check_prints_what_it_printed_before_for_a_system_without_ui_lgtm(world):  # AC-246.6
    repo, s = world
    system_repo(s["fixtures"], ALPHA, sys_doc("alpha"))
    render_ok(repo, base(operators=["kyverno"], systems={"alpha": {"repo": ALPHA}}))
    p, out = check(repo)
    assert p.returncode == 0, out
    assert [ln for ln in stdout_lines(p) if ln.startswith("OK: alpha")] == [f"OK: alpha {ALPHA} needs: none"], out
    assert "lgtm" not in out


def test_ac_246_6_a_system_with_ui_lgtm_renders_no_lgtm_of_its_own_and_needs_it_from_the_cluster_repo(tmp_path):  # AC-246.6 (spec 247: the last sentence is amended)
    from resources_fixtures import comp, ok, platform_render_module, system
    from system_fixtures import write_system
    doc = system(None, {"api": comp("api")})
    doc["environments"]["dev"]["observability"] = {"ui": "lgtm"}
    g = ok(tmp_path / "render", doc)
    assert not [k for k in g if k.startswith("operators/")]
    r = platform_render_module("render_246_needs")
    assert "lgtm" in r.operator_needs(r.load_system(write_system(tmp_path / "needs", doc)))["dev"]


def test_ac_246_6_the_system_renders_lgtm_application_keeps_its_default_path():  # AC-246.6
    app = sysmod().lgtm_application("https://example/x", "https://kubernetes.default.svc")
    assert app["spec"]["source"]["path"] == "operators/lgtm" and app["metadata"]["name"] == "operator-lgtm"


# ---------------- AC-246.7: the template comment and the guide ----------------

def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def guide() -> str:
    return flat((ROOT / "docs" / "CLUSTERS.md").read_text())


def test_ac_246_7_the_template_comment_lists_lgtm_among_the_allowed_names():  # AC-246.7
    text = (ROOT / "templates" / "cluster-gitops" / "cluster.yaml.jinja").read_text()
    comment = text.split("operators: [", 1)[0]
    assert re.search(r"allowed names.*\blgtm\b", flat(comment)), comment


def test_ac_246_7_the_guide_no_longer_says_a_cluster_repo_never_installs_lgtm():  # AC-246.7
    text = guide()
    assert "never installs `lgtm`" not in text and "`lgtm` is not a cluster-repo operator" not in text


def test_ac_246_7_the_guide_says_how_to_list_declare_external_and_who_needs_lgtm():  # AC-246.7
    text = guide()
    assert re.search(r"list `lgtm`[^.]*`operators`|`lgtm` in `operators`|operators: \[[^\]]*\blgtm\b", text), "how to list it"
    assert re.search(r"(exception file|clusters/<name>/cluster\.yaml)[^.]*lgtm|lgtm[^.]*(exception file|clusters/<name>/cluster\.yaml)", text)
    assert '- lgtm: {external: "<x.y.z>"}' in text
    assert "observability: {ui: lgtm}" in text or "`ui: lgtm`" in text
    assert re.search(r"every environment with[^.]*ui: lgtm", text), "a system needs lgtm for every environment with ui: lgtm"


def test_ac_246_7_the_guide_says_how_to_replace_an_lgtm_extra_with_the_listed_operator():  # AC-246.7
    text = guide()
    assert "operator-lgtm" in text and "extra" in text.lower()
    steps = re.search(r"remove the extra.*list `lgtm`", text, re.S | re.I)
    assert steps, "the replacement steps: remove the extra, then list lgtm"


def test_ac_246_7_the_guide_warns_about_grafana_behind_the_gateway_and_advises_external():  # AC-246.7
    text = guide()
    assert "grafana.localhost" in text and "Host header" in text
    assert re.search(r"shared or public cluster[^.]*external", text)
