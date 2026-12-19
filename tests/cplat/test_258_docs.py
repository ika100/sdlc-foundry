"""Spec 258 acceptance tests, the docs and the changelog (AC-258.9).

The domain model guide, the site concept page, the `system.yaml` reference comment of the renderer (and its copy in the cluster repo
template), the gitops-app CLAUDE.md template and a changelog fragment all describe `schedule`, `command` and `suspend`; no text names
CronJobs as a reason for an external component. A test names its criterion in a `# AC-258.n` comment."""
import ast
import re
from pathlib import Path

import pytest

from changelog_support import changelog_entry

ROOT = Path(__file__).resolve().parents[2]
RENDERERS = ["templates/gitops-app/scripts/render.py", "templates/cluster-gitops/scripts/system_render.py"]


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def section(doc: str, heading: str) -> str:
    """The text of a Markdown section: from its heading to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    start = doc.find("\n" + heading + "\n")
    assert start >= 0, f"no section {heading!r}"
    rest = doc[start + len(heading) + 2:]
    end = re.search(rf"(?m)^#{{1,{level}}} ", rest)
    return rest[:end.start()] if end else rest


def test_the_key_tables_list_schedule_command_and_suspend_ac_258_9():  # AC-258.9
    rows = {ln.split("|")[1].strip(): ln for ln in text("docs/DOMAIN-MODEL.md").splitlines() if ln.startswith("| ") and ln.count("|") >= 3}
    service = rows["service or website component"]
    assert "`schedule`" in service and "`command`" in service
    inst = rows["`components.<c>.instances.<env>`"]
    assert "`schedule`" in inst and "`suspend`" in inst


def test_the_domain_model_has_a_section_with_an_example_ac_258_9():  # AC-258.9
    body = section(text("docs/DOMAIN-MODEL.md"), "### Running on a schedule")
    assert "<!-- sample: illustration -->" in body, "the example is marked as an illustration (the doc sample runner)"
    fence = re.search(r"```yaml\n(.*?)```", body, re.S)
    assert fence, "an example in YAML"
    for needle in ("schedule:", "command:", "suspend: true"):
        assert needle in fence.group(1), needle


def test_the_section_states_the_rules_of_a_scheduled_component_ac_258_9():  # AC-258.9
    body = section(text("docs/DOMAIN-MODEL.md"), "### Running on a schedule")
    for needle in ("UTC", "Forbid", "restartPolicy: Never", "300", "no URL (scheduled), smoke skipped"):
        assert needle in body, needle
    assert re.search(r"(?i)three successful and three failed|3 successful and 3 failed", body)
    assert re.search(r"(?i)list of arguments", body), "`command` is a list of arguments, not a shell string"
    assert re.search(r"(?i)removing `suspend`|remove `suspend`", body) and re.search(r"(?i)resum", body)
    assert re.search(r"(?i)last run", body) and "suspended" in body, "status shows the last run and suspended"
    assert re.search(r"(?i)one-off|run-job", body), "it says that a one-off run is not offered"
    for key in ("port", "probes", "expose", "replicas", "scale", "metrics", "provides"):
        assert f"`{key}`" in body, f"{key} is named as refused together with schedule"


def test_the_section_follows_scaling_an_instance_ac_258_9():  # AC-258.9
    doc = text("docs/DOMAIN-MODEL.md")
    assert "### Running on a schedule" in doc, "the guide has the section"
    assert doc.index("### Scaling an instance") < doc.index("### Running on a schedule")


def test_the_site_concept_page_has_a_short_paragraph_that_links_to_the_guide_ac_258_9():  # AC-258.9
    body = section(text("site/src/content/docs/concepts/domain-model.md"), "## Running on a schedule")
    assert "schedule" in body and "suspend" in body
    assert re.search(r"\]\([^)]*DOMAIN-MODEL[^)]*\)|\]\([^)]*domain-model[^)]*\)", body), "it links to the guide"
    assert len(body.split()) < 150, "a short paragraph"


@pytest.mark.parametrize("path", RENDERERS)
def test_the_reference_comment_shows_the_new_keys_ac_258_9(path):  # AC-258.9
    doc = ast.get_docstring(ast.parse(text(path)))
    own = [ln for ln in doc.splitlines() if "schedule:" in ln and "backup" not in ln and "retention" not in ln]
    assert own, "a `schedule:` example of a component (the backup schedule of spec 117 does not count)"
    assert "command:" in doc and "suspend: true" in doc


@pytest.mark.parametrize("path", RENDERERS)
def test_the_external_component_note_no_longer_names_cronjobs_ac_258_9(path):  # AC-258.9
    doc = ast.get_docstring(ast.parse(text(path)))
    note = doc[doc.index("External component (spec 069"):].split("\n\n")[0]
    assert "CronJob" not in note


def test_the_gitops_app_claude_md_drops_cronjobs_as_a_reason_ac_258_9():  # AC-258.9
    doc = text("templates/gitops-app/CLAUDE.md.jinja")
    bullet = next(ln for ln in doc.splitlines() if ln.startswith("- **External components**"))
    assert "CronJob" not in bullet
    assert re.search(r"`schedule`", doc), "one line says that a scheduled component uses `schedule`"


def test_no_guide_names_cronjobs_as_a_reason_for_an_external_component_ac_258_9():  # AC-258.9
    for path in ("docs/DOMAIN-MODEL.md", "site/src/content/docs/concepts/domain-model.md", "templates/gitops-app/CLAUDE.md.jinja"):
        for ln in text(path).splitlines():
            assert not (re.search(r"(?i)\bexternal\b", ln) and "CronJobs" in ln and "cannot express" in ln), f"{path}: {ln[:100]}"


def test_a_changelog_fragment_lists_the_change_ac_258_9():  # AC-258.9
    entries = changelog_entry(re.compile(r"(?i)\bschedule\b.*\bsuspend\b|\bsuspend\b.*\bschedule\b", re.S), fragment="258-*.added.md")
    assert entries, "a fragment docs/changelog.d/258-<slug>.added.md describes the scheduled component"
    entry = entries[0]
    for needle in ("schedule", "command", "suspend", "--schedule", "--suspend", "--resume", "/platform:update", "CronJob"):
        assert needle in entry, needle
    assert re.search(r"(?i)status", entry) and re.search(r"(?i)smoke", entry)
