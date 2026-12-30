"""Spec 293 acceptance test: the guide section on the GitHub App says how to limit a session (AC-293.8).

Each claim is checked as keywords close together (same sentence or list item), in any case and spacing, not as one fixed phrase."""
import re
from pathlib import Path

GUIDE = Path("docs/unattended-delivery.md")


def section() -> str:
    text = GUIDE.read_text()
    m = re.search(r"^## One GitHub App[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, "no section 'One GitHub App ...' in docs/unattended-delivery.md"
    return re.sub(r"\s+", " ", m.group(1).replace("`", ""))


def near(first: str, second: str, window: int = 160) -> bool:
    """`first` and `second` (regexes) occur within `window` characters of each other, in either order."""
    body = section()
    return bool(re.search(rf"(?:{first}).{{0,{window}}}(?:{second})|(?:{second}).{{0,{window}}}(?:{first})", body, re.I))


def test_the_guide_shows_how_to_turn_limited_access_on_and_off():  # AC-293.8
    body = section()
    for verb in ("limited", "full", "show"):
        assert f"cplat system github-access {verb}" in body, verb
    assert near(r"github-access limited", r"turn(s|ed)? on|start|limit", 200)
    assert near(r"github-access full", r"turn(s|ed)? off|end|lift|back", 200)


def test_the_guide_calls_it_a_guardrail_because_the_full_login_stays_on_the_machine():  # AC-293.8
    assert near(r"guardrail", r"not (a )?security boundary", 120)
    assert near(r"security boundary", r"full (GitHub )?login", 200)
    assert near(r"full (GitHub )?login", r"(stays|remains|is still|still)[^.]{0,30}(machine|computer|laptop)", 120)


def test_the_guide_says_it_is_made_for_one_person_not_for_teams():  # AC-293.8
    assert near(r"one person|a single person|one user", r"not (for )?teams?|no teams?|teams? (are|is) not", 160)


def test_the_guide_tells_the_owner_of_an_existing_app_how_to_grant_the_two_permissions():  # AC-293.8
    assert near(r"(existing|older|earlier|before)[^.]{0,60}App|App[^.]{0,40}(created )?before", r"cplat platform app setup", 300)
    assert near(r"cplat platform app setup", r"Checks", 300) and near(r"cplat platform app setup", r"Actions", 300)
    assert near(r"Checks", r"Actions", 40) and near(r"Checks|Actions", r"grant|accept", 200)


def test_the_guide_lists_what_does_not_work_in_a_limited_session():  # AC-293.8
    assert near(r"workflow", r"by hand|manual", 120) and near(r"workflow", r"push", 120)
    assert near(r"GitHub Packages|packages", r"gh auth token", 160) and near(r"gh auth token", r"devbox run cluster-up", 160)
    assert near(r"gh api user", r"not work|fails?|cannot|unavailable|refus", 160)
    assert near(r"gh api user|gh auth token|workflow", r"terminal (outside|of your own|beside)|outside (the|a) (limited )?session", 400)
