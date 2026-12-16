"""Spec 248 acceptance tests: the template and shape are called `system` (AC-248.8).

Contract: docs/specs/248-.../design.md ("Registry", "Template path line"). The registry entry, `shapes.canonical`, detection by
`scripts/detect-shape.sh`, `cplat shape`, the refusal of `gitops-app` as input and the `/platform:update` line run on temporary
repos; the update test renders the system template once per process (the ADR-052 shared renders) and runs the real update."""
import copy
import json
import re
import subprocess

import pytest

import core
import cplat
import newsvc
import shapes
import update
from support_248 import ROOT, World, git, system_repo, svc_doc

DETECT = ROOT / "scripts" / "detect-shape.sh"
UNSUPPORTED = "/component:* commands do not apply to a system repo; use /system:spec, /component:add or /instance:promote"
LINE = "template path: templates/gitops-app → templates/system (the shape is called system from 6.0)"


def entry(sid="system"):
    found = shapes.get(sid)
    assert found is not None, f"shapes.yml has no shape '{sid}'"
    return found


def detect(path) -> str:
    done = subprocess.run(["bash", str(DETECT), str(path)], text=True, capture_output=True)
    return done.stdout.strip()


def with_answers(tmp_path, src: str):
    d = tmp_path / "repo"
    d.mkdir()
    (d / ".copier-answers.yml").write_text(f"_src_path: {src}\nproject_name: x\n")
    return d


# ---------------- the registry ----------------

def test_the_registry_has_the_shape_system_in_place_of_gitops_app():  # AC-248.8
    e = entry()
    assert (e["plugin"], e["template"], e["deployable"], e["library"]) == ("system", "system", False, False)
    assert e["detection"]["copier_src"] == "templates/system"
    assert "applications/*/applicationset.yaml" in e["detection"]["sniff"]
    assert e["formerly"] == {"ids": ["gitops-app"], "copier_src": ["templates/gitops-app"]}
    assert shapes.get("gitops-app") is None
    assert "gitops-app" not in [s["id"] for s in shapes.load()] and "system" in [s["id"] for s in shapes.load()]
    assert (ROOT / "templates" / "system").is_dir() and not (ROOT / "templates" / "gitops-app").exists()


def test_valid_shapes_are_exactly_the_registry_ids():  # AC-248.8
    done = subprocess.run(["python3", str(ROOT / "scripts" / "shapes.py"), "ids"], text=True, capture_output=True)
    ids = done.stdout.split()
    assert "system" in ids and "gitops-app" not in ids
    assert sorted(ids) == sorted(s["id"] for s in shapes.load_all())
    assert sorted(s["id"] for s in core.registry.load()) == sorted(s["id"] for s in shapes.load())


def test_a_former_id_is_canonical_and_everything_else_stays():  # AC-248.8
    canonical = getattr(shapes, "canonical", None)
    assert canonical, "shapes.canonical does not exist yet (design.md)"
    assert canonical("gitops-app") == "system"
    assert [canonical(s) for s in ("system", "service-go", "library-python", "cluster-gitops", "nope")] == ["system", "service-go", "library-python", "cluster-gitops", "nope"]


def test_the_copier_sources_of_a_shape_include_its_former_ones():  # AC-248.8
    srcs = getattr(shapes, "copier_srcs", None)
    assert srcs, "shapes.copier_srcs does not exist yet (design.md)"
    assert srcs(entry()) == ["templates/system", "templates/gitops-app"]
    assert srcs(entry("service-go")) == ["templates/service-go"]


def test_the_registry_check_refuses_a_former_id_that_is_another_shapes_id():  # AC-248.8
    base = shapes.load_all()
    mutated = copy.deepcopy(base)
    system = next((e for e in mutated if e["id"] == "system"), None)
    assert system is not None, "shapes.yml has no shape 'system'"
    system["formerly"] = {"ids": ["service-go"], "copier_src": ["templates/gitops-app"]}
    before = {*shapes.validate(base), *shapes.check_files(base)}
    after = [*shapes.validate(mutated), *shapes.check_files(mutated)]
    assert any("service-go" in err for err in after if err not in before), after


# ---------------------------- detection ----------------------------

@pytest.mark.parametrize("src", ["gh:ika100/sdlc-foundry/templates/system", "gh:ika100/sdlc-foundry/templates/gitops-app", "templates/system"])
def test_detection_returns_system_for_the_template_and_its_former_path(tmp_path, src):  # AC-248.8
    assert detect(with_answers(tmp_path, src)) == "system"


def test_detection_sniffs_system_from_the_application_sets(tmp_path):  # AC-248.8
    d = tmp_path / "bare"
    (d / "applications" / "shop").mkdir(parents=True)
    (d / "applications" / "shop" / "applicationset.yaml").write_text("kind: ApplicationSet\n")
    assert detect(d) == "system"


def test_the_shape_of_a_system_repo_is_system_and_component_commands_do_not_apply(tmp_path, capsys):  # AC-248.8
    for name, src in (("new", "templates/system"), ("old", "templates/gitops-app")):
        repo = system_repo(tmp_path / name, {"shop": svc_doc()}, src=src, shape="x")
        capsys.readouterr()
        assert cplat.main(["shape", "--repo", str(repo)]) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["shape"] == "system" and out["plugin"] == "system" and out["deployable"] is False
        assert out["unsupported"] == UNSUPPORTED


# ---------------- input ----------------

def listed_ids(error) -> set[str]:
    """The words of the list of valid shapes a refusal carries in its hint (the message names the refused value)."""
    return set(re.findall(r"[a-z][a-z0-9-]*", error.hint or ""))


def test_gitops_app_given_as_input_is_an_unknown_shape_that_lists_the_valid_ones():  # AC-248.8
    base = ["x1", "d", "--no-github", "--org", "acme"]
    for argv in (["--shape", "gitops-app"], ["--type", "gitops-app"], ["--type", "system"]):
        with pytest.raises(core.PlatformError) as e:
            newsvc.resolve([*base, *argv])
        value = argv[1]
        assert f"unknown shape '{value}'" in str(e.value), str(e.value)
        listed = listed_ids(e.value)
        assert {"system", "service-go"} <= listed, listed
        assert "gitops-app" not in listed, listed


def test_adopt_refuses_gitops_app_as_an_unknown_shape_that_lists_the_valid_ones(tmp_path):  # AC-248.8
    import adopt
    repo = tmp_path / "bare"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    with pytest.raises(core.PlatformError) as e:
        adopt.resolve(["--type", "gitops-app", "--repo", str(repo), "--dry-run"])
    assert "unknown shape 'gitops-app'" in str(e.value)
    listed = listed_ids(e.value)
    assert {"system", "service-go"} <= listed and "gitops-app" not in listed, listed


# ---------------- the topic ----------------

def test_only_deployable_shapes_get_the_deployable_service_topic(tmp_path, monkeypatch, capsys):  # AC-248.8
    deployable = {s["id"] for s in shapes.load() if s["deployable"]}
    assert "system" not in deployable and not {s["id"] for s in shapes.load() if s["library"]} & deployable
    w = World(tmp_path, monkeypatch, capsys)
    w.system()
    for type_, lang, topic in (("service", "go", True), ("library", "python", False)):
        rc, out, err = w.new("--dry-run", name=f"t-{type_}", type_=type_, lang=lang)
        assert rc == 0, err
        assert ("add topic deployable-service" in out) is topic, out


def test_the_system_shape_gets_no_deployable_service_topic(monkeypatch):  # AC-248.8
    monkeypatch.setattr(core, "has_gh", lambda: True)               # the plan of a repo that goes to GitHub
    monkeypatch.setattr(core, "gh_login", lambda: "acme")
    steps = {}
    for shape in ("system", "library-python", "service-go"):
        req = newsvc.resolve(["x1", "d", "--shape", shape, "--org", "acme", "--dry-run"])
        steps[shape] = [ln for ln in newsvc.plan(req).will_do if "deployable-service" in ln]
    assert steps["system"] == [] and steps["library-python"] == []
    assert len(steps["service-go"]) == 1, steps                       # control: a deployable shape still gets it


# ---------------- /platform:update ----------------

def old_system(tmp_path, shared_renders):
    """A copy of the system template's render, stamped as a 5.x repo that still names `templates/gitops-app`; and its baseline."""
    def build(workdir):
        from system_fixtures import copier_render
        return copier_render(ROOT / "templates" / "system", workdir / "shop-gitops", project_name="shop-gitops", app_name="shop", github_org="acme")
    try:
        repo = shared_renders.copy("248 system render", build, tmp_path / "repo")
        base = shared_renders.copy("248 system render", build, tmp_path / "base")
    except Exception as err:  # noqa: BLE001  (the template does not render yet: the test fails here, not in a fixture)
        pytest.fail(f"templates/system does not render: {err}")
    answers = repo / ".copier-answers.yml"
    if not answers.is_file():
        pytest.fail("templates/system does not render a system repo (no .copier-answers.yml)")
    answers.write_text("\n".join("_src_path: gh:ika100/sdlc-foundry/templates/gitops-app" if ln.startswith("_src_path:") else ln
                                 for ln in answers.read_text().splitlines()) + "\n")
    (repo / ".platform-version").write_text("platform: 5.40.0\nshape: gitops-app\nref: main\n")
    if not (repo / ".git").exists():
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "old stamp")
    return repo, base


@pytest.mark.parametrize("flags", [(), ("--migrate",)], ids=["update", "update-migrate"])
def test_update_rewrites_the_template_path_in_its_one_commit_and_names_it(tmp_path, shared_renders, monkeypatch, capsys, flags):  # AC-248.8
    repo, base = old_system(tmp_path, shared_renders)
    monkeypatch.setattr(update, "render_baseline", lambda *a, **k: base)
    before = int(git(repo, "rev-list", "--count", "HEAD").strip())
    capsys.readouterr()
    assert update.main(["--repo", str(repo), "--skip-tasks", "--json", *flags]) == 0
    did = json.loads(capsys.readouterr().out)["did"]
    assert did.count(LINE) == 1, did
    answers = (repo / ".copier-answers.yml").read_text()
    assert "templates/system" in answers and "templates/gitops-app" not in answers
    assert int(git(repo, "rev-list", "--count", "HEAD").strip()) - before == 1
    assert "shape: system" in (repo / ".platform-version").read_text()
