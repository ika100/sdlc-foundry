"""Spec 274 acceptance tests: the 4.x commands and the 4.x migration are removed (AC-274.1 to AC-274.9).

Seams: the marketplace and plugin folders on disk, `cplat.main` for the 4.x names and for `platform update`, the doctor's
`check_migration`, the fleet world of spec 096, the tracked files, the guide page and the records. The contract is design.md.
The constants `model.LAST_5X_TAG`, `GUIDE_4X`, `FROM_4X` and `FROM_4X_HINT` are read inside each test, so a missing one fails that test.
"""
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

import core
import cplat
from changelog_support import changelog_entry
from fleet_world import row, seed, world  # noqa: F401  (fixtures)
from system_fixtures import ROOT

PLUGINS = ROOT / "plugins"
MARKET = ROOT / ".claude-plugin" / "marketplace.json"
GUIDE = ROOT / "docs" / "migrating-from-4x.md"
TAG = "v5.42.2"


def git(repo, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, text=True, capture_output=True,
                          check=True).stdout.strip()


def market() -> dict[str, dict]:
    return {p["name"]: p for p in json.loads(MARKET.read_text())["plugins"]}


def major(version: str) -> int:
    return int(version.split(".")[0])


# ---------------- AC-274.1: no tombstones, no app and gitops ----------------

def test_the_marketplace_has_no_app_and_no_gitops_plugin_ac_274_1():  # AC-274.1
    names = set(market())
    assert "app" not in names and "gitops" not in names
    assert not (PLUGINS / "app").exists() and not (PLUGINS / "gitops").exists()


def test_no_plugin_contains_a_tombstone_command_ac_274_1():  # AC-274.1
    tombs = [f.relative_to(ROOT).as_posix() for f in PLUGINS.glob("*/commands/*.md") if "moved-to" in f.read_text().split("---")[1]]
    assert tombs == []


def test_shared_and_svc_stay_installable_without_commands_ac_274_1():  # AC-274.1
    assert {"shared", "svc"} <= set(market())
    for plugin in ("shared", "svc"):
        assert not list((PLUGINS / plugin).glob("commands/*.md"))
        assert (PLUGINS / plugin / ".claude-plugin" / "plugin.json").is_file()
        assert list((PLUGINS / plugin / "agents").glob("*.md"))
    assert (PLUGINS / "shared" / "bin" / "cplat").is_file() and (PLUGINS / "shared" / "hooks" / "hooks.json").is_file()
    assert (PLUGINS / "svc" / "skills").is_dir()


# ---------------- AC-274.2: the cplat 4.x names are unknown commands ----------------

OLD_NAMES = ["new-app", "status", "app-ship", "new-service", "compose", "ship", "build", "addon", "promote", "secret", "smoke",
             "triage", "doctor", "update-service", "fleet", "retro"]


def stubbed(monkeypatch):
    calls = []
    for name in ["newapp", "status", "appship", "newsvc", "compose", "ship", "buildcmd", "addon", "promote", "secret", "smoke", "triage",
                 "doctor", "update", "fleet", "runs", "retro", "runlist"]:
        m = types.ModuleType(name)
        m.main = lambda argv, name=name: calls.append((name, list(argv))) or 0
        monkeypatch.setitem(sys.modules, name, m)
    return calls


@pytest.mark.parametrize("argv", [[n, "anything"] for n in OLD_NAMES] + [["runs", "report"]])
def test_a_4x_cplat_name_is_the_unknown_command_error_with_exit_2_ac_274_2(monkeypatch, capsys, argv):  # AC-274.2
    calls = stubbed(monkeypatch)
    assert cplat.main(argv) == 2
    cap = capsys.readouterr()
    assert cap.out.strip() == cplat.__doc__.strip()          # the usage text, as for any unknown name
    assert " in 5.0" not in cap.err and "is `cplat" not in cap.err
    assert calls == []


# ---------------- AC-274.3: the doctor and the update name the removed plugins ----------------

def settings_file(path: Path, plugins: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"enabledPlugins": plugins}))


def test_doctor_warns_that_the_enabled_app_and_gitops_plugins_no_longer_exist_ac_274_3(tmp_path, monkeypatch):  # AC-274.3
    import doctor
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = tmp_path / "r"
    settings_file(repo / ".claude" / "settings.json", {"app@sdlc-foundry": True, "gitops@sdlc-foundry": True, "svc@sdlc-foundry": True})
    rows = [r for r in doctor.check_migration(repo) if r["name"] == "plugins (removed)"]
    assert len(rows) == 1 and rows[0]["status"] == "warn"
    assert rows[0]["detail"] == "app@sdlc-foundry, gitops@sdlc-foundry enabled in .claude/settings.json: these plugins no longer exist"
    fix = rows[0]["fix"]
    assert fix.startswith("delete app@sdlc-foundry, gitops@sdlc-foundry from enabledPlugins in ") and ".claude/settings.json" in fix


def test_doctor_has_one_row_per_settings_file_that_enables_one_ac_274_3(tmp_path, monkeypatch):  # AC-274.3
    import doctor
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    repo = tmp_path / "r"
    settings_file(repo / ".claude" / "settings.json", {"svc@sdlc-foundry": True, "gitops@sdlc-foundry": False})
    settings_file(home / ".claude" / "settings.json", {"gitops@sdlc-foundry": True})
    rows = [r for r in doctor.check_migration(repo) if r["name"] == "plugins (removed)"]
    assert len(rows) == 1 and rows[0]["status"] == "warn"
    assert rows[0]["detail"] == "gitops@sdlc-foundry enabled in ~/.claude/settings.json: these plugins no longer exist"
    fix = rows[0]["fix"]
    assert fix.startswith("delete gitops@sdlc-foundry from enabledPlugins in ") and fix.endswith("~/.claude/settings.json")


def test_doctor_is_quiet_without_the_removed_plugins_ac_274_3(tmp_path, monkeypatch):  # AC-274.3
    import doctor
    import model
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = tmp_path / "r"
    settings_file(repo / ".claude" / "settings.json", {"svc@sdlc-foundry": True})
    assert [r for r in doctor.check_migration(repo) if r["name"] == "plugins (removed)"] == []
    assert model.FROM_4X_HINT                                 # the constant the 4.x-files row uses exists


def test_doctor_4x_files_row_points_to_the_last_5x_release_ac_274_3(tmp_path, monkeypatch):  # AC-274.3
    import doctor
    import model
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = tmp_path / "r"
    (repo / "applications" / "shop").mkdir(parents=True)
    (repo / "applications" / "shop" / "app.yaml").write_text("name: shop\n")
    (row_,) = [r for r in doctor.check_migration(repo) if r["name"] == "system.yaml"]
    assert row_["status"] == "warn" and "app.yaml" in row_["detail"]
    assert row_["fix"] == model.FROM_4X_HINT


@pytest.fixture()
def repo5(tmp_path, new_service):
    """A component repo stamped 5.0.0 whose settings still enable the two removed plugins next to its own entries."""
    new_service(["upd-go", "desc", "--type", "service", "--lang", "go", "--no-github", "--skip-tasks", "--dir", str(tmp_path), "--org", "acme"])
    repo = tmp_path / "upd-go"
    (repo / ".platform-version").write_text("platform: 5.0.0\nshape: service-go\nref: main\n")
    f = repo / ".claude" / "settings.json"
    d = json.loads(f.read_text())
    d["enabledPlugins"].update({"app@sdlc-foundry": True, "gitops@sdlc-foundry": True, "mine@elsewhere": True})
    f.write_text(json.dumps(d, indent=2) + "\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "old plugins")
    return repo


def test_update_of_a_5x_repo_removes_the_two_entries_and_keeps_the_others_ac_274_3(repo5, capsys):  # AC-274.3
    before = json.loads((repo5 / ".claude" / "settings.json").read_text())["enabledPlugins"]
    assert cplat.main(["platform", "update", "--repo", str(repo5), "--skip-tasks"]) == 0
    out = capsys.readouterr().out
    after = json.loads((repo5 / ".claude" / "settings.json").read_text())["enabledPlugins"]
    assert "app@sdlc-foundry" not in after and "gitops@sdlc-foundry" not in after
    assert after["mine@elsewhere"] is True
    assert {k for k in before if k not in ("app@sdlc-foundry", "gitops@sdlc-foundry")} <= set(after)
    lines = [ln for ln in out.splitlines() if "plugins removed:" in ln]       # also outside a migration
    assert lines, out
    assert "app@sdlc-foundry" in lines[0] and "gitops@sdlc-foundry" in lines[0]


# ---------------- AC-274.4: a 4.x repo is refused with one line ----------------

@pytest.fixture()
def repo4(tmp_path, new_service):
    new_service(["old-go", "desc", "--type", "service", "--lang", "go", "--no-github", "--skip-tasks", "--dir", str(tmp_path), "--org", "acme"])
    repo = tmp_path / "old-go"
    (repo / ".platform-version").write_text("platform: 4.7.0\nshape: service-go\nref: main\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "stamp 4.7.0")
    return repo


def refused(repo, capsys, *flags):
    import model
    head, branches = git(repo, "rev-parse", "HEAD"), git(repo, "branch", "--list")
    rc = cplat.main(["platform", "update", "--repo", str(repo), "--skip-tasks", *flags])
    err = capsys.readouterr().err
    assert rc == 1
    assert f"ERROR: {model.FROM_4X}" in err and f"fix: {model.FROM_4X_HINT}" in err
    assert git(repo, "rev-parse", "HEAD") == head and git(repo, "branch", "--list") == branches
    assert git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize("flags", [(), ("--migrate",), ("--dry-run",), ("--json",), ("--migrate", "--dry-run")])
def test_update_of_a_repo_stamped_below_5_0_changes_nothing_and_exits_1_ac_274_4(repo4, capsys, flags):  # AC-274.4
    refused(repo4, capsys, *flags)


def test_update_of_a_repo_without_a_stamp_is_refused_the_same_way_ac_274_4(repo4, capsys):  # AC-274.4
    git(repo4, "rm", "-q", ".platform-version")
    git(repo4, "commit", "-qm", "no stamp")
    refused(repo4, capsys)


@pytest.mark.parametrize("flags", [(), ("--migrate",)])
def test_update_of_a_system_repo_with_app_yaml_is_refused_ac_274_4(tmp_path, new_service, capsys, flags):  # AC-274.4
    new_service(["old-sys", "d", "--shape", "system", "--no-github", "--skip-tasks", "--dir", str(tmp_path), "--org", "acme"])
    repo = tmp_path / "old-sys"
    (repo / "applications" / "shop").mkdir(parents=True)
    (repo / "applications" / "shop" / "app.yaml").write_text("name: shop\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "4.x files")
    refused(repo, capsys, *flags)


def test_the_refusal_line_names_the_last_5x_release_and_the_guide_ac_274_4():  # AC-274.4
    import model
    assert model.LAST_5X_TAG == TAG
    assert model.GUIDE_4X == "https://github.com/ika100/sdlc-foundry/blob/main/docs/migrating-from-4x.md"
    assert model.FROM_4X == (f"6.0 cannot update a 4.x repo: move it to the last 5.x release ({TAG}) first, "
                             f"as {model.GUIDE_4X} describes")
    assert model.FROM_4X_HINT == f"CPLAT_REF={TAG} cplat platform update --migrate, merge its PR, then cplat platform update --migrate"


# ---------------- AC-274.5: the guide gives the exact commands ----------------

def test_the_guide_gives_the_two_step_path_with_the_last_5x_tag_in_order_ac_274_5():  # AC-274.5
    text = GUIDE.read_text()
    step1 = f"CPLAT_REF={TAG} cplat platform update --migrate"
    assert step1 in text and f"CPLAT_REF={TAG} cplat platform fleet update" in text
    first = text.index(step1)
    later = [m.start() for m in re.finditer(r"(?m)^\s*cplat platform update --migrate\s*$", text) if m.start() > first]
    assert later, "the update to 6.0 (`cplat platform update --migrate` with the 6.0 platform) follows the 5.x step"
    assert first < later[0]
    assert text.index("/plugin") < first                       # the plugins are updated first


def test_the_guide_keeps_the_5_0_section_and_drops_the_removal_promise_ac_274_5():  # AC-274.5
    text = GUIDE.read_text()
    assert re.search(r"(?m)^## Migrating from 4\.x to 5\.0", text)
    assert TAG in text.split("## Migrating from 4.x to 5.0", 1)[1]
    assert "removed in 6.0" not in text and "leaves the marketplace in 6.0" not in text


# ---------------- AC-274.6: the fleet lists a 4.x repo as failed ----------------

@pytest.mark.parametrize("dry", [False, True])
def test_the_fleet_lists_a_4x_repo_as_failed_without_a_pr_and_updates_the_rest_ac_274_6(world, dry):  # AC-274.6
    import model
    world.add("acme/old4", "4.3.0")
    world.add("acme/fine", "5.40.0")
    rc, doc, _ = world.json(*(["--dry-run"] if dry else []))
    old = row(doc, "acme/old4")
    assert rc == 1
    assert old == {"repo": "acme/old4", "from": "4.3.0", "to": None, "outcome": "failed", "reason": model.FROM_4X, "pr": None}
    assert ("clone", "acme/old4") not in world.log and not world.calls_for("acme/old4", "pr", "create")
    assert world.branches("acme/old4") == ["main"]
    fine = row(doc, "acme/fine")
    assert fine["reason"] != model.FROM_4X
    assert ("clone", "acme/fine") in world.log


# ---------------- AC-274.7: the frozen parts are gone ----------------

GONE = ("scripts/cplat/migrate" + "5.py", "scripts/cplat/assets/render_v" + "4.py", "scripts/tombstones" + ".py")
OUTSIDE = ("docs/CHANGELOG.md", "docs/changelog.d/", "docs/specs/", "docs/adr/", "tests/cplat/fixtures/e2e_scope_134_prs.json")


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, text=True, capture_output=True, check=True).stdout.split("\n")
    return [p for p in out if p and (ROOT / p).is_file()]


def test_the_4x_migration_the_frozen_renderer_and_the_tombstone_check_do_not_exist_ac_274_7():  # AC-274.7
    files = set(tracked())
    assert [g for g in GONE if g in files or (ROOT / g).exists()] == []


def test_no_tracked_file_uses_them_ac_274_7():  # AC-274.7
    pattern = re.compile("migrate" + "5|render_v" + "4|tombstones" + r"\.py")
    here = Path(__file__).resolve().relative_to(ROOT).as_posix()
    hits = []
    for p in tracked():
        if p == here or p.startswith(OUTSIDE):
            continue
        try:
            text = (ROOT / p).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits += [f"{p}:{n}" for n, ln in enumerate(text.splitlines(), 1) if pattern.search(ln)]
    assert hits == []


# ---------------- AC-274.8 (guard): what stays works ----------------

def test_update_migrate_on_a_5x_repo_still_runs_ac_274_8(repo5, capsys):  # AC-274.8
    assert cplat.main(["platform", "update", "--repo", str(repo5), "--skip-tasks", "--migrate"]) == 0
    assert "ERROR" not in capsys.readouterr().err


def test_component_add_still_takes_from_k8s_ac_274_8():  # AC-274.8
    import compose
    assert compose.build_parser().parse_args(["add", "api", "--from-k8s"]).from_k8s is True


# ---------------- AC-274.9: the records ----------------

def test_shared_and_svc_have_a_new_major_in_the_manifest_and_the_marketplace_ac_274_9():  # AC-274.9
    for plugin, new_major in (("shared", 2), ("svc", 5)):
        manifest = json.loads((PLUGINS / plugin / ".claude-plugin" / "plugin.json").read_text())["version"]
        assert major(manifest) >= new_major and manifest == market()[plugin]["version"]


def test_adr_054_says_the_promised_removal_is_done_ac_274_9():  # AC-274.9
    text = (ROOT / "docs" / "adr" / "054-five-zero-interface-and-proved-migration.md").read_text()
    assert re.search(r"(?m)^## .*6\.0.*spec 274", text)
    section = re.split(r"(?m)^## .*6\.0.*spec 274.*$", text, maxsplit=1)[1]
    assert "render_v4.py" in section and "CPLAT_REF" in section


def test_the_breaking_fragment_names_what_goes_and_the_way_from_4x_to_6_0_ac_274_9():  # AC-274.9
    (entry, *_) = changelog_entry(re.compile(r"CPLAT_REF=v5\.42\.2.*migrating-from-4x|migrating-from-4x.*CPLAT_REF=v5\.42\.2", re.S),
                                  fragment="274-*.breaking.md") or [""]
    for needle in ("/svc:ship", "/shared:doctor", "/app:build", "/gitops:compose", "`app`", "`gitops`", "cplat platform update --migrate"):  # interface: the command the fragment must give
        assert needle in entry, needle


def test_the_docs_the_plugin_deps_and_the_rules_checks_pass_ac_274_9(capsys):  # AC-274.9
    # the end state the three checks must pass in: no removed plugin and no tombstone command in the tree
    assert not (PLUGINS / "app").exists() and not (PLUGINS / "gitops").exists()
    assert not list(PLUGINS.glob("*/commands/*.md")) or all("moved-to" not in f.read_text() for f in PLUGINS.glob("*/commands/*.md"))
    assert not list((PLUGINS / "shared").glob("commands/*.md")) and not list((PLUGINS / "svc").glob("commands/*.md"))
    for script in ("check-docs.py", "check-plugin-deps.py"):
        p = subprocess.run([sys.executable, f"scripts/{script}"], cwd=ROOT, capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
    assert cplat.main(["platform", "rules", "check", "--repo", str(ROOT)]) == 0
    capsys.readouterr()
    assert core.platform_version()
