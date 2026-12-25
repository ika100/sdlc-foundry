"""#1703: pip-audit runs with uvx: a Nix build of it that breaks upstream must not stop `devbox install` in every new Python repo."""
import re
import sys

import pytest

import update
from system_fixtures import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import bump_template_pins as pins  # noqa: E402

PYTHON = ("service-python", "library-python")


@pytest.mark.parametrize("template", PYTHON)
def test_pip_audit_is_no_devbox_package_and_its_version_is_pinned_where_it_runs(template):
    t = ROOT / "templates" / template
    assert "pip-audit@" not in (t / "devbox.json").read_text()
    text = (t / "scripts" / "deps.sh").read_text()
    assert re.search(r"^PIP_AUDIT_VERSION=\d+\.\d+\.\d+\b", text, re.M) and 'uvx --from "pip-audit==$PIP_AUDIT_VERSION"' in text
    assert "devbox.json" not in text


def test_an_update_drops_the_package_and_keeps_the_repos_own():
    old = {"packages": ["uv@latest", "pip-audit@2.10.1"]}
    repo = {"packages": ["uv@latest", "pip-audit@2.10.1", "jq@latest"]}
    merged, kept, replaced = update.merge_devbox(repo, {"packages": ["uv@latest"]}, old)
    assert merged["packages"] == ["uv@latest", "jq@latest"]
    assert kept == ["packages jq@latest"] and replaced == [("packages pip-audit", "pip-audit@2.10.1")]     # the report names it


def test_an_update_keeps_a_dropped_package_the_repo_pinned_itself():
    repo = {"packages": ["uv@latest", "pip-audit@2.9.0"]}
    old = {"packages": ["uv@latest", "pip-audit@2.10.1"]}
    assert update.merge_devbox(repo, {"packages": ["uv@latest"]}, old)[0]["packages"] == ["uv@latest", "pip-audit@2.9.0"]


@pytest.mark.parametrize("newest,want,said", [("2.11.0", "2.11.0", "2.10.1 -> 2.11.0"), ("3.0.0", "2.10.1", "new major"), (None, "2.10.1", "could not resolve")])
def test_the_pin_follows_pypi_within_its_major(tmp_path, monkeypatch, newest, want, said):
    f = tmp_path / "service-python" / "scripts" / "deps.sh"
    f.parent.mkdir(parents=True)
    f.write_text("PIP_AUDIT_VERSION=2.10.1   # why\n")
    monkeypatch.setattr(pins, "pypi_version", lambda name: newest)
    changes, notes = pins.bump_pip_audit(tmp_path)
    assert f.read_text() == f"PIP_AUDIT_VERSION={want}   # why\n" and said in " ".join(changes + notes)
