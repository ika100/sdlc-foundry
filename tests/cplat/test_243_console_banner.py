"""Spec 243 acceptance tests: the console's setup banner names FAIL and WARN delivery rows (AC-243.6)."""
from pathlib import Path

from console import layout, sources

JS = Path(__file__).resolve().parents[2] / "scripts" / "cplat" / "console" / "static" / "console.js"
FAIL_ROW = {"status": "fail", "name": "secret SERVICE_REPOS_READ_TOKEN",
            "detail": "set but not delivered to workflows (checked 2026-12-10)",
            "fix": "set it as a repo secret (gh secret set SERVICE_REPOS_READ_TOKEN -R acme/shop-gitops) or an environment secret",
            "delivery": {"kind": "secret", "name": "SERVICE_REPOS_READ_TOKEN", "repo": "acme/shop-gitops",
                         "state": "not_delivered", "checked": "2026-12-10", "set_in": ["organization"]}}
WARN_ROW = {"status": "warn", "name": "variable CI_RUNNER", "detail": "set; delivery not checked since never",
            "fix": "gh workflow run tokens -R acme/shop-gitops",
            "delivery": {"kind": "variable", "name": "CI_RUNNER", "repo": "acme/shop-gitops", "state": "unchecked",
                         "checked": None, "set_in": ["repo"]}}
OK_ROW = {"status": "ok", "name": "secret ALERTS_TOKEN", "detail": "delivered to workflows (checked 2026-12-10)", "fix": None,
          "delivery": {"kind": "secret", "name": "ALERTS_TOKEN", "repo": "acme/shop-gitops", "state": "delivered",
                       "checked": "2026-12-10", "set_in": ["repo"]}}
PLAIN_ROW = {"status": "warn", "name": "secret GITOPS_TOKEN", "detail": "not set", "fix": "gh secret set GITOPS_TOKEN"}
GH_ROW = {"status": "fail", "name": "gh", "detail": "missing", "fix": "brew install gh"}


def doctor_source(rows):
    src = sources.Source("doctor", ["cplat", "platform", "doctor", "--json"])
    src.data = rows
    return src


def test_the_banner_names_each_failing_or_warning_delivery_row_with_the_doctors_text():  # AC-243.6
    out = sources.banner(doctor_source([OK_ROW, PLAIN_ROW, FAIL_ROW, WARN_ROW]))
    assert out == [{"piece": FAIL_ROW["name"], "detail": FAIL_ROW["detail"], "fix": FAIL_ROW["fix"]},
                   {"piece": WARN_ROW["name"], "detail": WARN_ROW["detail"], "fix": WARN_ROW["fix"]}]


def test_the_prerequisite_entries_stay_in_front_and_keep_their_shape():  # AC-243.6
    out = sources.banner(doctor_source([FAIL_ROW, GH_ROW]))
    assert out == [{"piece": "gh", "fix": "brew install gh"},
                   {"piece": FAIL_ROW["name"], "detail": FAIL_ROW["detail"], "fix": FAIL_ROW["fix"]}]


def test_no_delivery_gap_leaves_the_banner_empty():  # AC-243.6
    assert sources.banner(doctor_source([OK_ROW, PLAIN_ROW])) == []
    assert [e["piece"] for e in sources.banner(doctor_source([OK_ROW, PLAIN_ROW, FAIL_ROW]))] == [FAIL_ROW["name"]]


def test_the_page_banner_renders_detail_and_fix_with_the_delivery_heading():  # AC-243.6
    entries = sources.banner(doctor_source([FAIL_ROW, WARN_ROW]))
    html = layout._banner(entries)
    assert "<strong>secret SERVICE_REPOS_READ_TOKEN</strong>: set but not delivered to workflows (checked 2026-12-10)" in html
    assert "gh secret set SERVICE_REPOS_READ_TOKEN -R acme/shop-gitops" in html
    assert "gh workflow run tokens -R acme/shop-gitops" in html
    assert "CI does not receive every secret it needs" in html
    assert "is missing" not in html


def test_a_mixed_banner_keeps_the_old_heading_and_the_missing_wording_for_prerequisites():  # AC-243.6
    html = layout._banner(sources.banner(doctor_source([GH_ROW, FAIL_ROW])))
    assert "Some actions are off until this is fixed" in html
    assert "<strong>gh</strong> is missing." in html
    assert "CI does not receive every secret it needs" not in html
    assert "set but not delivered to workflows" in html


def test_the_live_banner_script_renders_detail_entries_too():  # AC-243.6
    text = JS.read_text(encoding="utf-8")
    start = text.index("function applyState") if "function applyState" in text else 0
    body = text[start:]
    assert "CI does not receive every secret it needs" in body
    assert "createTextNode" in body and ".detail" in body
    assert '": "' in body                                         # piece, then ": ", then the detail
    assert ". fix: " in body                                    # `<piece>: <detail>. fix: <fix>`
    banner = body[body.index("var banner"):][:2500]
    assert ".innerHTML" not in banner and "insertAdjacentHTML" not in banner   # text nodes only
    assert "b.piece" in banner and "b.fix" in banner
