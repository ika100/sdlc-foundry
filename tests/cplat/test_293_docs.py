"""Spec 293 acceptance test: the guide section on the GitHub App says how to limit a session (AC-293.8)."""
import re
from pathlib import Path

GUIDE = Path("docs/unattended-delivery.md")


def section() -> str:
    text = GUIDE.read_text()
    m = re.search(r"^## One GitHub App[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, "no section 'One GitHub App ...' in docs/unattended-delivery.md"
    return m.group(1)


def test_the_guide_shows_how_to_turn_limited_access_on_and_off():  # AC-293.8
    body = section()
    for command in ("cplat system github-access limited", "cplat system github-access full", "cplat system github-access show"):
        assert command in body, command


def test_the_guide_calls_it_a_guardrail_for_one_person_not_a_security_boundary():  # AC-293.8
    body = section().lower()
    assert "guardrail" in body and "not a security boundary" in body
    assert "full login stays on the machine" in body
    assert "one person" in body and "not for teams" in body


def test_the_guide_tells_the_owner_of_an_existing_app_to_grant_the_two_permissions():  # AC-293.8
    body = section()
    assert "cplat platform app setup" in body
    assert re.search(r"Checks", body) and re.search(r"Actions", body)
    assert re.search(r"(existing|older|earlier) App", body, re.I)


def test_the_guide_lists_what_does_not_work_in_a_limited_session():  # AC-293.8
    body = section()
    assert re.search(r"workflow", body, re.I)
    assert "gh auth token" in body and "devbox run cluster-up" in body
    assert "gh api user" in body
    assert re.search(r"terminal outside", body)
