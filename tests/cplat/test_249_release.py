"""Spec 249 acceptance tests, what the 6.0 release publishes (AC-249.9): the cluster guide, the BREAKING changelog entry and the
`breaking` fragment kind that makes the entry possible.

Contract: design.md decisions 12 and section 8. The guide is read by what it names (keys, defaults, the check lines, the section for
hand-made pull secrets), never by a whole sentence. A fragment `docs/changelog.d/249-*.breaking.md` is the entry until the release moves
it into the `### BREAKING` section of docs/CHANGELOG.md; the test holds on both sides of that move (changelog_support)."""
import re

from changelog_support import changelog_entry
from system_fixtures import ROOT

GUIDE = ROOT / "docs" / "CLUSTERS.md"


def guide() -> str:
    return GUIDE.read_text()


def section(title: str) -> str:
    text = guide()
    m = re.search(rf"^(#+) {re.escape(title)}\s*$", text, re.M)
    assert m, f"docs/CLUSTERS.md has no heading '{title}'"
    rest = text[m.end():]
    nxt = re.search(rf"^#{{1,{len(m.group(1))}}} ", rest, re.M)
    return rest[:nxt.start()] if nxt else rest


# ---------------- the cluster guide ----------------

def test_ac_249_9_the_guide_has_a_section_for_gateway_secret_store_and_pull_secret():  # AC-249.9
    body = section("Gateway, secret store and pull secret")
    for needle in ("gateway", "pullSecret", "kube-system", "traefik-gateway", "ghcr.io", "ghcr-pull"):
        assert needle in body, needle


def test_ac_249_9_the_guide_describes_the_credential_and_where_the_person_stores_it():  # AC-249.9
    body = section("Gateway, secret store and pull secret")
    for needle in ("read:packages", "personal access token", "#1366", "username", "token", "<key>"):
        assert needle in body, needle


def test_ac_249_9_the_guide_quotes_the_check_lines():  # AC-249.9
    body = section("Gateway, secret store and pull secret")
    for needle in ("declares", "set gateway: {name:", "set secretStore: {name:", "pullSecret needs external-secrets"):
        assert needle in body, needle


def test_ac_249_9_the_guide_explains_how_to_replace_a_hand_made_pull_secret():  # AC-249.9
    body = section("Replace a hand-made pull secret")
    for needle in ("doctor", "delete secret", "ghcr-pull"):
        assert needle in body, needle


def test_ac_249_9_the_guide_leaves_runners_and_cluster_wide_services_to_hand_written_extras():  # AC-249.9
    body = section("Gateway, secret store and pull secret")
    assert "ai-ops" in body and "runner" in body.lower() and "extras" in body


# ---------------- the BREAKING entry and its fragment kind ----------------

def released_breaking() -> list[str]:
    """The `### BREAKING` blocks of docs/CHANGELOG.md (after the release has moved the fragment there)."""
    text = (ROOT / "docs" / "CHANGELOG.md").read_text()
    return re.findall(r"^### BREAKING\s*\n(.*?)(?=^#{2,3} |\Z)", text, re.M | re.S)


def test_ac_249_9_the_changelog_lists_the_change_as_breaking():  # AC-249.9
    fragments = changelog_entry("pullSecret", fragment="249-*.breaking.md") if list((ROOT / "docs" / "changelog.d").glob("249-*.breaking.md")) else []
    released = [b for b in released_breaking() if "pullSecret" in b]
    assert fragments or released, "a fragment docs/changelog.d/249-*.breaking.md, or a ### BREAKING entry of the release, names pullSecret"
    entry = " ".join(fragments or released)
    for needle in ("gateway", "pullSecret", "ghcr-pull", "cluster-up"):
        assert needle in entry, needle


def test_ac_249_9_a_breaking_fragment_is_a_valid_fragment_that_the_release_puts_under_breaking():  # AC-249.9
    import platrelease_changelog as cl
    assert cl.parse_fragment("249-x.breaking.md", "**Change.** Text.\n") == ("BREAKING", "**Change.** Text.")
    assert cl.parse_fragment("1-a.added.md", "a")[0] == "Added"
    assert cl.FORM == "<id>-<slug>.<breaking|added|changed|fixed>.md"


def test_ac_249_9_the_release_assembles_breaking_before_added():  # AC-249.9
    import platrelease_changelog as cl
    out = cl.assemble("", [("460-d.added.md", "**New add.**\n"), ("249-b.breaking.md", "**Break.**\n"), ("500-f.fixed.md", "**Fix.**\n")])
    assert re.findall(r"(?m)^### (.+)$", out) == ["BREAKING", "Added", "Fixed"]
    assert "**Break.**" in out.split("### BREAKING")[1].split("###")[0]


def test_ac_249_9_a_breaking_fragment_name_is_read_from_the_folder(tmp_path):  # AC-249.9
    import platrelease_changelog as cl
    d = tmp_path / cl.FRAGMENTS
    d.mkdir(parents=True)
    (d / "249-x.breaking.md").write_text("**Break.** x.\n")
    assert cl.read_fragments(tmp_path) == [("249-x.breaking.md", "**Break.** x.\n")]


def test_ac_249_9_the_fragment_readme_names_the_fourth_kind():  # AC-249.9
    assert "<id>-<slug>.<breaking|added|changed|fixed>.md" in (ROOT / "docs" / "changelog.d" / "README.md").read_text()
