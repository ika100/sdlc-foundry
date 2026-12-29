"""Spec 261: `cplat spec docs` decides whether a spec gets the docs step (AC-261.1 .. AC-261.4, the settings half of AC-261.14).

Seams: `spec.main(["docs" | "check", ...])` on repos named by their `.copier-answers.yml`, as in spec 219's tests; the settings
opt-out through `settings.docs_opt_out`. Contract: design.md, "`cplat spec docs <id> [--json]`" and "Front matter and settings"."""
from __future__ import annotations

import json

import pytest

import core
import settings
import spec
from core import PlatformError

SPEC_ID = "007-todos"

ENDPOINT_AC = "Given a list of todos, when `GET /todos/count` is called, then it returns 200 with the number of todos."
FLAG_AC = "Given the command line, when the tool runs with `--verbose`, then each step is logged."
ENV_AC = "Given `LOG_LEVEL` is set to DEBUG, then debug records are written."
CONFIG_AC = "Given a new configuration key `page_limit`, when it is set, then lists stop at that many entries."
VISIBLE_AC = "Given a cart, when the person opens the checkout page, then the total is shown above the pay button."
HIDDEN_AC = "Given an order, when the payment provider confirms it, then the order is stored as paid within 5 seconds."

SPEC_MD = """---
spec_id: {spec_id}
title: Todos
status: approved
priority: P1
{field}---

# 007 — Todos

## Problem

People cannot count their todos.

## Stories

As a person, I want a number, so that I know my load.

## Acceptance criteria

- **AC-007.1** {ac}
- **AC-007.2** Given an order, when it is paid, then a receipt number exists.
- ~~**AC-007.3**~~ withdrawn: `GET /refunds` moved to spec 009.

## Non-goals

- Refunds

## Open questions

None.

## Changelog

- 2026-12-20 created
"""


def repo(tmp_path, template: str | None = "service-python"):
    root = tmp_path / (template or "plain")
    root.mkdir()
    if template:
        (root / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/{template}\n")
    return root


def write_spec(root, *, ac=ENDPOINT_AC, field=""):
    d = root / "docs" / "specs" / SPEC_ID
    d.mkdir(parents=True, exist_ok=True)
    (d / "spec.md").write_text(SPEC_MD.format(spec_id=SPEC_ID, field=field, ac=ac))
    return d


def docs(root, capsys) -> dict:
    assert spec.main(["--repo", str(root), "docs", SPEC_ID, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def check(root, capsys) -> tuple[int, str]:
    rc = spec.main(["--repo", str(root), "check", SPEC_ID])
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def words(out: dict, ac: str = "AC-007.1") -> str:
    return " ".join(out["matched"].get(ac, []))


# ---------------- AC-261.1: the spec's own field decides ----------------

def test_docs_needed_in_the_spec_decides_over_the_criteria(tmp_path, capsys):  # AC-261.1
    root = repo(tmp_path)
    write_spec(root, ac=HIDDEN_AC, field="docs: needed\n")
    out = docs(root, capsys)
    assert out["spec"] == SPEC_ID and out["docs"] == "needed" and out["source"] == "spec"
    assert out["reason"] == "docs: needed is set in spec.md"


def test_docs_none_in_the_spec_decides_over_the_criteria(tmp_path, capsys):  # AC-261.1
    root = repo(tmp_path)
    write_spec(root, ac=ENDPOINT_AC, field="docs: none\n")
    out = docs(root, capsys)
    assert out["docs"] == "none" and out["source"] == "spec" and out["reason"] == "docs: none is set in spec.md"


def test_an_unknown_docs_value_fails_the_check_naming_the_allowed_values(tmp_path, capsys):  # AC-261.1
    root = repo(tmp_path)
    write_spec(root, field="docs: maybe\n")
    rc, out = check(root, capsys)
    assert rc == 1
    assert "spec.md: docs must be one of needed, none (got maybe)" in out


def test_the_json_has_exactly_the_contract_keys(tmp_path, capsys):  # AC-261.1
    root = repo(tmp_path)
    write_spec(root, field="docs: needed\n")
    assert set(docs(root, capsys)) == {"spec", "docs", "source", "reason", "matched"}


def test_the_text_answer_is_one_line_with_the_reason(tmp_path, capsys):  # AC-261.1
    root = repo(tmp_path)
    write_spec(root, field="docs: needed\n")
    reason = docs(root, capsys)["reason"]
    assert spec.main(["--repo", str(root), "docs", SPEC_ID]) == 0
    assert capsys.readouterr().out.strip() == f"{SPEC_ID}: needed — {reason}"


# ---------------- AC-261.2: the detector ----------------

@pytest.mark.parametrize("ac,needle", [
    (ENDPOINT_AC, "/todos/count"),
    (FLAG_AC, "--verbose"),
    (ENV_AC, "LOG_LEVEL"),
    (CONFIG_AC, "configuration key"),
    (VISIBLE_AC, "page"),
])
def test_a_criterion_a_consumer_sees_needs_docs_and_names_the_word(tmp_path, capsys, ac, needle):  # AC-261.2
    root = repo(tmp_path)
    write_spec(root, ac=ac)
    out = docs(root, capsys)
    assert out["docs"] == "needed" and out["source"] == "detector"
    assert needle.lower() in words(out).lower()
    assert needle.lower() in out["reason"].lower() and "AC-007.1" in out["reason"]
    assert out["reason"].startswith("a criterion changes what a consumer or user sees: ")


def test_nothing_a_consumer_sees_needs_no_docs(tmp_path, capsys):  # AC-261.2
    root = repo(tmp_path)
    write_spec(root, ac=HIDDEN_AC)
    out = docs(root, capsys)
    assert out["docs"] == "none" and out["source"] == "detector" and out["matched"] == {}
    assert out["reason"] == "no active criterion changes an endpoint, flag, configuration key or visible behaviour"


def test_a_withdrawn_criterion_does_not_count(tmp_path, capsys):  # AC-261.2
    root = repo(tmp_path)
    write_spec(root, ac=HIDDEN_AC)
    out = docs(root, capsys)
    assert "AC-007.3" not in out["matched"] and out["docs"] == "none"


def test_matched_is_kept_per_criterion_even_when_the_field_decides(tmp_path, capsys):  # AC-261.2
    root = repo(tmp_path)
    write_spec(root, field="docs: none\n")
    out = docs(root, capsys)
    assert "/todos/count" in words(out)


# ---------------- AC-261.3: a field the detector contradicts is a warning ----------------

def test_a_field_that_disagrees_passes_the_check_with_a_warning(tmp_path, capsys):  # AC-261.3
    root = repo(tmp_path)
    write_spec(root, field="docs: none\n")
    rc, out = check(root, capsys)
    assert rc == 0
    lines = [ln for ln in out.splitlines() if ln.startswith("WARNING:")]
    assert len(lines) == 1
    line = lines[0]
    assert line.startswith(f"WARNING: {SPEC_ID}: docs: none is set in spec.md, but the detector answers needed")
    assert "(AC-007.1)" in line and "/todos/count" in line.lower()


def test_a_needed_field_the_detector_does_not_confirm_warns_too(tmp_path, capsys):  # AC-261.3
    root = repo(tmp_path)
    write_spec(root, ac=HIDDEN_AC, field="docs: needed\n")
    rc, out = check(root, capsys)
    assert rc == 0
    assert f"WARNING: {SPEC_ID}: docs: needed is set in spec.md, but the detector answers none (no criterion matched)" in out


@pytest.mark.parametrize("ac,field", [(ENDPOINT_AC, "docs: needed\n"), (HIDDEN_AC, "docs: none\n"), (ENDPOINT_AC, "")])
def test_a_field_that_agrees_or_is_absent_prints_no_docs_warning(tmp_path, capsys, ac, field):  # AC-261.3
    root = repo(tmp_path)
    write_spec(root, ac=ac, field=field)
    rc, out = check(root, capsys)
    assert rc == 0 and "detector answers" not in out
    assert docs(root, capsys)["docs"] in ("needed", "none")      # the detector answers, and the field is not contradicted


# ---------------- AC-261.4: the shape must declare the step ----------------

@pytest.mark.parametrize("template", ["library-python", "library-typescript", None])
def test_a_shape_without_the_step_answers_none_whatever_the_spec_says(tmp_path, capsys, template):  # AC-261.4
    root = repo(tmp_path, template)
    write_spec(root, field="docs: needed\n")
    out = docs(root, capsys)
    assert out["docs"] == "none" and out["source"] == "shape" and out["matched"] == {}
    assert out["reason"] == f"{template or 'no shape'} has no docs step"


@pytest.mark.parametrize("template", ["service-python", "service-java", "service-go", "service-typescript", "service-dotnet", "web-nextjs"])
def test_a_shape_with_the_step_follows_the_detector(tmp_path, capsys, template):  # AC-261.4
    root = repo(tmp_path, template)
    write_spec(root)
    out = docs(root, capsys)
    assert out["docs"] == "needed" and out["source"] == "detector"


# ---------------- AC-261.14: `docs: none` in .platform-settings.yml opts the repo out ----------------

def test_the_settings_opt_out_beats_the_spec_field(tmp_path, capsys):  # AC-261.14
    root = repo(tmp_path)
    (root / ".platform-settings.yml").write_text("docs: none\n")
    write_spec(root, field="docs: needed\n")
    out = docs(root, capsys)
    assert out["docs"] == "none" and out["source"] == "settings" and out["matched"] == {}
    assert out["reason"] == "docs: none is set in .platform-settings.yml"


def test_the_shape_check_comes_before_the_settings(tmp_path, capsys):  # AC-261.14
    root = repo(tmp_path, "library-python")
    (root / ".platform-settings.yml").write_text("docs: none\n")
    write_spec(root)
    assert docs(root, capsys)["source"] == "shape"


def test_docs_opt_out_reads_only_none(tmp_path):  # AC-261.14
    root = repo(tmp_path)
    assert settings.docs_opt_out(root) is False
    (root / ".platform-settings.yml").write_text("failure_summary: on\n")
    assert settings.docs_opt_out(root) is False
    (root / ".platform-settings.yml").write_text("docs: none\n")
    assert settings.docs_opt_out(root) is True


def test_any_other_docs_setting_is_an_error(tmp_path):  # AC-261.14
    root = repo(tmp_path)
    (root / ".platform-settings.yml").write_text("docs: always\n")
    with pytest.raises(PlatformError) as e:
        settings.docs_opt_out(root)
    assert "docs must be none, got 'always'" in str(e.value)


def test_the_platform_repo_itself_has_no_docs_step(capsys):  # AC-261.4
    assert core.registry.get("platform").get("docs_writer") is None
    assert spec.main(["--repo", str(core.PLATFORM_ROOT), "docs", "261-generated-repos-get-a-docs-step", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["docs"] == "none" and out["source"] == "shape" and out["reason"] == "platform has no docs step"
