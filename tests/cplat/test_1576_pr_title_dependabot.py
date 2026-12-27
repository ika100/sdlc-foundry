"""#1576: the pr-title job lifts the length limit for Dependabot PRs and keeps it for everyone else."""
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = sorted(p.parent.parent.parent.name for p in (ROOT / "templates").glob("*/.github/workflows/ci.yml")
                   if "PR_TITLE:" in p.read_text())
GROUPED = "chore(deps): Bump jetify-com/devbox-install-action from 0.15.0 to 0.16.0 in the all group"


def _script(template):
    text = (ROOT / "templates" / template / ".github/workflows/ci.yml").read_text()
    text = text.replace("${{ '{{' }}", "${{").replace("{{ '}}' }}", "}}")   # undo the Copier escape
    wf = yaml.safe_load(text)
    return wf["jobs"]["pr-title"]["steps"][0]["run"]


def _run(template, title, author):
    r = subprocess.run(["bash", "-c", _script(template)], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "PR_TITLE": title, "PR_AUTHOR": author})
    return r.returncode


def test_the_templates_were_found():
    assert len(TEMPLATES) >= 10


@pytest.mark.parametrize("template", TEMPLATES)
def test_a_grouped_dependabot_title_passes(template):
    assert len(GROUPED.split(": ", 1)[1]) > 72
    assert _run(template, GROUPED, "dependabot[bot]") == 0


@pytest.mark.parametrize("template", TEMPLATES)
def test_a_long_title_from_a_person_still_fails(template):
    assert _run(template, GROUPED, "someone") == 1


@pytest.mark.parametrize("template", TEMPLATES)
def test_dependabot_still_needs_a_conventional_type(template):
    assert _run(template, "Bump x from 1 to 2", "dependabot[bot]") == 1
