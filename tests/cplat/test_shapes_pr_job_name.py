"""Spec 255: `shapes.pr_job_name` gives the name a pull request sees for a job whose name has the reuse form."""
import shapes

REUSE = ("${{ needs.reuse.outputs.reuse == 'true' && format('quality (reused from PR #{0} run {1})', "
         "needs.reuse.outputs.pr, needs.reuse.outputs.run) || 'quality (ruff + mypy)' }}")


def test_a_literal_name_passes_through():
    assert shapes.pr_job_name("ci-extra") == "ci-extra"
    assert shapes.pr_job_name("docker (${{ matrix.arch }})") == "docker (${{ matrix.arch }})"


def test_a_reuse_name_gives_its_fallback():
    assert shapes.pr_job_name(REUSE) == "quality (ruff + mypy)"


def test_a_malformed_expression_comes_back_unchanged():
    for bad in ("${{ needs.x.outputs.y && 'a' }}", "${{ needs.reuse.outputs.reuse == 'true' && format('a') }}"):
        assert shapes.pr_job_name(bad) == bad


def test_the_service_python_escape_form_is_handled_after_workflow(tmp_path):
    f = tmp_path / "ci.yml"
    escaped = "${{ '{{' }}" + REUSE[3:-2] +"{{ '}}' }}"          # Copier's escape of the opening and the closing braces
    f.write_text("jobs:\n  quality:\n    name: \"" + escaped + "\"\n")      # quoted: ` #{0}` would start a YAML comment
    name = shapes.workflow(f)["jobs"]["quality"]["name"]
    assert shapes.pr_job_name(name) == "quality (ruff + mypy)"
