"""Unit tests of `ghapp` beyond the acceptance tests: the error paths of `mint` and the store."""
import pytest

import support_242 as s
from support_242 import APP_ID, GITOPS, HOLDER, FakeGH


def test_a_connection_error_is_a_network_error(monkeypatch):
    ghapp = s.mod("ghapp")

    def boom(*a, **k):
        raise OSError("down")

    FakeGH().install(monkeypatch)
    monkeypatch.setattr(ghapp, "api", boom)
    with pytest.raises(ghapp.AppError) as e:
        ghapp.mint(APP_ID, s.rsa_key().pkcs1, [GITOPS], {"contents": "read"}, holder=HOLDER)
    assert (e.value.reason, e.value.repo) == ("network error", HOLDER)


def test_an_empty_key_is_key_missing_without_a_request(monkeypatch):
    ghapp = s.mod("ghapp")
    gh = FakeGH(selected={GITOPS}).install(monkeypatch)
    with pytest.raises(ghapp.AppError) as e:
        ghapp.mint(APP_ID, "  ", [GITOPS], {"contents": "read"}, holder=HOLDER)
    assert e.value.reason == "key missing" and gh.calls == []


def test_an_owner_that_is_no_file_name_has_no_stored_app(monkeypatch, tmp_path):
    ghapp = s.mod("ghapp")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert ghapp.stored("../x") is None
