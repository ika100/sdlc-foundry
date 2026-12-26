"""Unit tests of `appship_sched.pass_on` (spec 279, AC-279.4): the system ship keeps the PRs it passes on."""
import pytest

import appship_sched
import appship_state as state
from core import PlatformError

URL = "https://github.com/acme/shop-gitops/pull/12"
OTHER = "https://github.com/acme/shop-gitops/pull/13"
BAD = "https://github.com/acme/shop-gitops/issues/12"


@pytest.fixture
def gitops(tmp_path, monkeypatch):
    store = {"repos": {"shop-api": {"state": "running"}}}
    monkeypatch.setattr(state, "update", lambda d, fn: fn(store))
    return store


def test_pass_on_appends_without_duplicates(gitops):
    assert appship_sched.pass_on(None, "shop-api", [URL, OTHER, URL]) == [URL, OTHER]
    assert appship_sched.pass_on(None, "shop-api", [OTHER]) == []
    assert gitops["repos"]["shop-api"]["gitops_prs"] == [URL, OTHER]


def test_pass_on_refuses_a_bad_url_and_changes_nothing(gitops):
    with pytest.raises(PlatformError, match="is not a pull request URL"):
        appship_sched.pass_on(None, "shop-api", [URL, BAD])
    assert "gitops_prs" not in gitops["repos"]["shop-api"]


def test_pass_on_nothing_leaves_the_state_alone(gitops):
    assert appship_sched.pass_on(None, "shop-api", []) == []
    assert "gitops_prs" not in gitops["repos"]["shop-api"]
