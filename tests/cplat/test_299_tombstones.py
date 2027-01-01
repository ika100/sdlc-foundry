"""Spec 299 acceptance tests: the two explore commands are one-line tombstones (AC-299.1, AC-299.2).

Seam: the plugin folders and the marketplace on disk. The contract (design.md, "Tombstones") gives both files byte for byte;
the front matter is read as YAML, so a missing key fails the test that needs it."""
import json

import yaml

from system_fixtures import ROOT

PLUGINS = ROOT / "plugins"
MARKET = ROOT / ".claude-plugin" / "marketplace.json"

TOMBSTONE = """---
description: "Retired in 7.0: use /{shape}:spec <description>."
moved-to: /{shape}:spec
disable-model-invocation: true
---

Run no tool, agent or command, whatever the arguments. Reply with exactly this one line and nothing else:

`/{shape}:explore` is retired: use `/{shape}:spec <description>`.
"""


def front(path):
    return yaml.safe_load(path.read_text().split("---")[1])


def tombstones():
    return sorted(f.relative_to(ROOT).as_posix() for f in PLUGINS.glob("*/commands/*.md") if "moved-to" in front(f))


def test_component_explore_is_the_one_line_tombstone_byte_for_byte_ac_299_1():  # AC-299.1
    assert (PLUGINS / "component" / "commands" / "explore.md").read_text() == TOMBSTONE.format(shape="component")


def test_system_explore_is_the_one_line_tombstone_byte_for_byte_ac_299_1():  # AC-299.1
    assert (PLUGINS / "system" / "commands" / "explore.md").read_text() == TOMBSTONE.format(shape="system")


def test_a_tombstone_runs_nothing_and_the_model_cannot_start_it_ac_299_1():  # AC-299.1
    for shape in ("component", "system"):
        meta = front(PLUGINS / shape / "commands" / "explore.md")
        assert meta.get("disable-model-invocation") is True and meta.get("moved-to") == f"/{shape}:spec"
        assert "allowed-tools" not in meta, "a tombstone grants no tool"
        body = (PLUGINS / shape / "commands" / "explore.md").read_text()
        assert "$ARGUMENTS" not in body, "the body ignores every argument"


def test_the_only_tombstones_in_the_marketplace_are_the_two_explore_commands_ac_299_2():  # AC-299.2
    assert tombstones() == ["plugins/component/commands/explore.md", "plugins/system/commands/explore.md"]


def test_the_marketplace_has_no_app_and_no_gitops_plugin_and_no_folders_ac_299_2():  # AC-299.2
    names = {p["name"] for p in json.loads(MARKET.read_text())["plugins"]}
    assert "app" not in names and "gitops" not in names
    assert not (PLUGINS / "app").exists() and not (PLUGINS / "gitops").exists()
    assert tombstones() != [], "the two tombstones exist, so that the absence above is about app and gitops only"


def test_shared_and_svc_stay_installable_without_commands_ac_299_2():  # AC-299.2
    names = {p["name"] for p in json.loads(MARKET.read_text())["plugins"]}
    assert {"shared", "svc"} <= names
    for plugin in ("shared", "svc"):
        assert not list((PLUGINS / plugin).glob("commands/*.md"))
        assert (PLUGINS / plugin / ".claude-plugin" / "plugin.json").is_file()
        assert list((PLUGINS / plugin / "agents").glob("*.md"))
    assert (PLUGINS / "shared" / "bin" / "cplat").is_file() and (PLUGINS / "shared" / "hooks" / "hooks.json").is_file()
    assert (PLUGINS / "svc" / "skills").is_dir()
    assert tombstones() != [], "the two tombstones exist"
