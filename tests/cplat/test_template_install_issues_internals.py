"""Internals of scripts/template_install_issues.py (spec 276, t3)."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "template_install_issues.py"
spec = importlib.util.spec_from_file_location("template_install_issues", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_package_name_is_the_entry_before_the_at():
    assert mod.package_name("pip-audit@2.10.1") == "pip-audit"
    assert mod.package_name("jdk21") == "jdk21"


def test_collect_groups_failures_by_package_and_keeps_the_first_error():
    results = [
        {"template": "a", "packages": [{"name": "x", "entry": "x@1", "ok": False, "stage": "install", "error": "first"}]},
        {"template": "b", "packages": [{"name": "x", "entry": "x@1", "ok": False, "stage": "probe", "error": "second"},
                                       {"name": "y", "entry": "y", "ok": True}]},
    ]
    red = mod.collect(results)
    assert list(red) == ["x"]
    assert red["x"]["templates"] == {"a": "install", "b": "probe"} and red["x"]["error"] == "first"


def test_listed_templates_reads_only_the_templates_section():
    body = "## Package\n- package: `x`\n\n## Templates\n- a: install\n- b: probe\n\n## Run\n- c: d"
    assert mod.listed_templates(body) == {"a": "install", "b": "probe"}
