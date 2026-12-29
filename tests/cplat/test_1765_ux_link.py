"""#1765: `cplat spec check` reports a plan whose design.md and plan.md do not name ux.md (a done spec is left alone)."""
from __future__ import annotations

import spec
import spec_ux

SPEC = "001-demo"


def make(tmp_path, status: str, *, ux=True, plan=True, design_text="", plan_text=""):
    d = tmp_path / "docs" / "specs" / SPEC
    d.mkdir(parents=True)
    (d / "spec.md").write_text(f"---\nspec_id: {SPEC}\ntitle: t\nstatus: {status}\npriority: p2\n---\n# t\n")
    if ux:
        (d / spec_ux.UX_FILE).write_text("---\nspec_id: x\n---\n")
    if plan:
        (d / "plan.md").write_text(f"---\nspec_id: {SPEC}\n---\n{plan_text}\n")
    (d / "design.md").write_text(design_text)
    return spec.read(d)


def test_unlinked_ux_is_an_error(tmp_path):
    assert "neither design.md nor plan.md names ux.md" in spec_ux.link_errors(make(tmp_path, "approved"))[0]


def test_linked_from_design_or_plan_is_fine(tmp_path):
    assert spec_ux.link_errors(make(tmp_path / "a", "approved", design_text="see ux.md")) == []
    assert spec_ux.link_errors(make(tmp_path / "b", "approved", plan_text="UX: ux.md")) == []


def test_done_spec_gets_no_error(tmp_path):
    assert spec_ux.link_errors(make(tmp_path, "done")) == []


def test_no_ux_or_no_plan_gets_no_error(tmp_path):
    assert spec_ux.link_errors(make(tmp_path / "a", "approved", ux=False)) == []
    assert spec_ux.link_errors(make(tmp_path / "b", "approved", plan=False)) == []
