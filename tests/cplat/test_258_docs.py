"""Spec 258 acceptance tests, the docs and the changelog (AC-258.9).

The domain model lists `schedule`, `command` and `suspend` with an example, the `system.yaml` reference comment of the renderer shows
them, the external-component note no longer names CronJobs as a reason, and a changelog fragment lists the change. A test names its
criterion in a `# AC-258.n` comment."""
import ast
import re
from pathlib import Path

from changelog_support import changelog_entry

ROOT = Path(__file__).resolve().parents[2]
RENDERER = "templates/gitops-app/scripts/render.py"


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_the_domain_model_lists_the_keys_ac_258_9():  # AC-258.9
    rows = {ln.split("|")[1].strip(): ln for ln in text("docs/DOMAIN-MODEL.md").splitlines() if ln.startswith("| ") and ln.count("|") >= 3}
    service = rows["service or website component"]
    assert "`schedule`" in service and "`command`" in service
    inst = rows["`components.<c>.instances.<env>`"]
    assert "`schedule`" in inst and "`suspend`" in inst


def test_the_domain_model_has_an_example_with_the_three_keys_ac_258_9():  # AC-258.9
    fences = re.findall(r"```yaml\n(.*?)```", text("docs/DOMAIN-MODEL.md"), re.S)
    assert any("schedule:" in f and "command:" in f and "suspend: true" in f for f in fences), "a YAML example uses schedule, command and suspend"


def test_the_reference_comment_shows_the_new_keys_ac_258_9():  # AC-258.9
    doc = ast.get_docstring(ast.parse(text(RENDERER)))
    own = [ln for ln in doc.splitlines() if "schedule:" in ln and "backup" not in ln and "retention" not in ln]
    assert own, "a `schedule:` example of a component (the backup schedule of spec 117 does not count)"
    assert "command:" in doc and "suspend: true" in doc


def test_the_external_component_note_no_longer_names_cronjobs_ac_258_9():  # AC-258.9
    doc = ast.get_docstring(ast.parse(text(RENDERER)))
    note = doc[doc.index("External component (spec 069"):].split("\n\n")[0]
    assert "CronJob" not in note


def test_a_changelog_fragment_lists_the_change_ac_258_9():  # AC-258.9
    entries = changelog_entry(re.compile(r"(?is)(?=.*\bschedule\b)(?=.*CronJob)"), fragment="258-*.added.md")
    assert entries, "a fragment docs/changelog.d/258-<slug>.added.md describes the scheduled component"
