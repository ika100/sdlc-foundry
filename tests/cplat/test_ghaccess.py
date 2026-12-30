"""Unit tests of `ghaccess` beyond the acceptance tests of spec 293: stripping a limit leaves other git config alone."""
import os

import ghaccess
from waiting import with_prelude


def _real_gh(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text(with_prelude("#!/bin/sh\n"))
    (bindir / "gh").chmod(0o755)
    return bindir


def test_strip_env_renumbers_the_pairs_of_the_person(tmp_path):
    base = {"PATH": str(_real_gh(tmp_path)), "XDG_CACHE_HOME": str(tmp_path / "cache"), "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x", "GIT_CONFIG_KEY_1": "core.pager", "GIT_CONFIG_VALUE_1": "cat"}
    limited = ghaccess.session_env("shop", "acme", ["acme/shop-gitops"], base)
    # a pair of the person after the limit's pairs moves down when the limit goes
    limited["GIT_CONFIG_KEY_6"], limited["GIT_CONFIG_VALUE_6"], limited["GIT_CONFIG_COUNT"] = "pull.rebase", "true", "7"
    stripped = ghaccess.strip_env(limited)
    assert stripped["GIT_CONFIG_COUNT"] == "3" and stripped["GIT_CONFIG_KEY_2"] == "pull.rebase"
    assert "GIT_CONFIG_KEY_3" not in stripped and "CPLAT_APP_REPOS" not in stripped


def test_the_session_path_holds_the_shim_dir_once(tmp_path):
    base = {"PATH": str(_real_gh(tmp_path)), "XDG_CACHE_HOME": str(tmp_path / "cache")}
    once = ghaccess.session_env("shop", "acme", ["acme/shop-gitops"], base)
    twice = ghaccess.session_env("shop", "acme", ["acme/shop-gitops"], once)
    assert twice["PATH"].split(os.pathsep).count(str(ghaccess.shim_dir(base))) == 1
