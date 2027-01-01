"""Unit tests of scripts/gate-samples.py (spec 298, AC-298.1): kept samples and the lower-case owner."""
import importlib.util
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _script():
    spec = importlib.util.spec_from_file_location("gate_samples_kept_298", ROOT / "scripts" / "gate-samples.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_mixed_case_owner_leaves_no_trace_in_text_or_leaks():  # AC-298.1
    scrub = _script().Scrub("MixedOwner/svc-x")
    out = scrub.text("ghcr.io/mixedowner/svc-x:sha and MixedOwner")
    assert "mixedowner" not in out.lower()
    assert scrub.leaks("ghcr.io/mixedowner/x")


def test_a_lower_case_owner_adds_no_duplicate_pair():  # AC-298.1
    scrub = _script().Scrub("acmeco/svc-x")
    assert [old for old, _ in scrub.pairs].count("acmeco") == 1


def test_check_names_the_refresh_command(tmp_path, capsys):  # AC-298.1
    mod = _script()
    (tmp_path / "manifest.yml").write_text(yaml.safe_dump(
        {"template_workflow": mod.WORKFLOW, "samples": {"a.json": {"template_sha256": "0" * 64}}}))
    (tmp_path / "a.json").write_text(json.dumps({}))
    ns = type("A", (), {"out": str(tmp_path)})()
    assert mod.check(ns) == 1
    err = capsys.readouterr().err
    assert "cplat platform gate-samples refresh" in err and "scripts/gate-samples.py capture" in err
