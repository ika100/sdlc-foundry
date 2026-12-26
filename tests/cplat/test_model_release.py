"""Spec 113 acceptance tests: what the release says (AC-113.17).

A 4.x minor: `cplat --help` lists `model show [--json]`, no existing command changes, the changelog and the "Status" of the domain
model guide say what is in place, and no slash command is added for `cplat model show`."""
import re
from pathlib import Path

import cplat

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG = (ROOT / "docs" / "CHANGELOG.md")
GUIDE = (ROOT / "docs" / "DOMAIN-MODEL.md")

# the commands of 4.7.0 (cplat.COMMANDS before this spec): in 5.0 each is plumbing that kept its name or a moved name that answers with its new form
EXISTING = ["new-service", "new-app", "update-service", "doctor", "shape", "compose", "promote", "status", "secret", "addon", "feedback",
            "triage", "spec", "ship", "pr", "quiet", "validate", "app-ship", "smoke", "headless", "build", "runs", "retro", "deps", "alerts",
            "fleet", "budget", "adopt"]

# a 4.7 command is plumbing (still there) or gone (an unknown command since 6.0)
PLUMBING_KEPT = {"shape", "feedback", "spec", "pr", "quiet", "validate", "headless", "deps", "alerts", "budget", "adopt"}


def test_help_lists_model_show_ac_113_17(capsys):  # AC-113.17
    assert cplat.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "model show [--json]" in out
    line = next(ln for ln in out.splitlines() if "model show" in ln)
    assert "113" in line or "domain model" in line


def test_model_is_registered_and_nothing_else_changed_ac_113_17():  # AC-113.17
    assert cplat.PLUMBING["model"] == "modelcmd"
    missing = [c for c in EXISTING if c in PLUMBING_KEPT and c not in cplat.PLUMBING]
    assert missing == [], f"commands that disappeared: {missing}"


def unreleased() -> str:
    text = CHANGELOG.read_text()
    # spec 113 shipped in 4.8.0; the 5.0.0 section above it is spec 114's and says the opposite on purpose
    start = text.index("## [4.8.0]")
    end = re.search(r"^## \[", text[start + 1:], re.M)
    return text[start:start + 1 + end.start()] if end else text[start:]


def test_the_changelog_announces_the_model_and_that_nothing_else_changed_ac_113_17():  # AC-113.17
    entry = next((p for p in unreleased().split("\n\n") if "(113" in p or "113)" in p or "113:" in p), "")
    assert entry, "no entry for spec 113 under [Unreleased]"
    assert "cplat model show" in entry and "schema: 1" in entry and "5.0" in entry
    assert re.search(r"(?i)\bno\b[^.]*\bchanged\b", entry), "the entry must say that no command, flag, output format or file schema changed"
    assert re.search(r"(?i)slash command", entry)
    assert "ADR-053" in entry or "DOMAIN-MODEL" in entry or "domain-model" in entry.lower()


def test_the_guides_status_names_the_core_the_command_and_the_json_ac_113_17():  # AC-113.17
    status = next(ln for ln in GUIDE.read_text().splitlines() if ln.startswith("**Status:**"))
    assert "current" in status and "5.0" in status, status        # 4.x: "the internal core is in place"; since 5.0: the model is what runs
    assert "core is in place" not in status
    assert "cplat model show" in status
    assert "schema: 2" in status and "system.yaml" in status
    assert "lands in 4.x" not in status


def test_no_slash_command_is_added_for_the_model_ac_113_17():  # AC-113.17
    commands = sorted((ROOT / "plugins").glob("*/commands/*.md"))
    assert commands
    assert not [c for c in commands if c.stem == "model"]
    assert not [c.name for c in commands if "cplat model" in c.read_text() or "cplat.py model" in c.read_text()]
    assert (ROOT / "scripts" / "cplat" / "modelcmd.py").is_file(), "cplat model show lives in scripts/cplat/modelcmd.py"
