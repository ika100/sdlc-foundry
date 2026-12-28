"""#1471: the hand-over at the end of a ship (`cplat next --json --until dev`) does not ask for the step past dev: a staging
promotion or a release is no question there and stays a `next:` line under the screen. Without `--until` it is asked."""
from test_next_release_needs_staging_920 import deployable


def test_until_dev_asks_no_staging_promotion_and_names_it_as_next(tmp_path, monkeypatch, capsys):
    w = deployable(tmp_path, monkeypatch, "manual", staging=None)
    doc = w.doc(capsys, "--until", "dev")
    assert not any(q["header"] in ("Staging", "Release", "Prod") for q in doc["questions"])
    assert not any(i.startswith(("promote:", "release:")) for i in doc["waiting"]["items"])
    nxt = [ln for ln in doc["screen"].splitlines() if ln.startswith("next: ")]
    assert len(nxt) == 1 and "can go to staging" in nxt[0] and "/instance:promote shop-api --to staging" in nxt[0]
    assert "next: " in w.screen(capsys, "--until", "dev")


def test_without_until_the_staging_promotion_is_still_asked(tmp_path, monkeypatch, capsys):
    w = deployable(tmp_path, monkeypatch, "manual", staging=None)
    doc = w.doc(capsys)
    assert doc["questions"][0]["header"] == "Staging"
    assert not any(ln.startswith("next: ") for ln in doc["screen"].splitlines())
