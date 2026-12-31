"""Spec 242 (AC-242.6): a dispatcher unit authenticates through the owner's GitHub App when its key is stored on this host.

  unit_env(repo, slug, unit, env) -> env    the env a unit runs with: unchanged without a stored key of the slug's owner;
                                            else the App variables, a `gh` shim in front of PATH and git's credential helper

The shim asks `cplat platform app token --purpose unit --print` on every `gh` call, so a token is renewed in time (the token
cache makes that cheap); a failed mint stops the call, with no other credential. `CPLAT_GH_LOGIN=1` makes the shim skip the App
(`/user` refuses installation tokens). Commit identity and sign-off are never touched.
"""
from __future__ import annotations

import os
import shlex
from pathlib import Path

import dispatch_state as ds
import ghaccess
import ghapp
import ship
from detached import cplat_cmd

HELPER_KEY = "credential.https://github.com.helper"


def shim_dir(env: dict[str, str]) -> Path:
    return ghaccess.shim_dir(env)


def unit_env(repo: Path | str, slug: str, unit: dict, env: dict[str, str]) -> dict[str, str]:
    """`env` for the unit's process, without a session's limit; unchanged beyond that when no App key of the owner is stored."""
    env = ghaccess.strip_env(env)
    owner = slug.split("/", 1)[0]
    if not ghapp.stored(owner):
        return env
    worktree = Path(unit.get("worktree") or repo)
    shim = shim_dir(env)
    path = [p for p in env.get("PATH", os.defpath).split(os.pathsep) if p and Path(p) != shim]
    real_gh = ghaccess.real_gh(env)
    if not real_gh:
        return env
    cplat = cplat_cmd()
    ghaccess.write_shim(env)
    repos = [slug, *[g for g in ship.gitops_apps(worktree) if g != slug]]
    out = dict(env)
    out["CPLAT_APP_OWNER"] = owner
    out["CPLAT_APP_PURPOSE"] = "unit"
    out["CPLAT_REAL_GH"] = real_gh
    out["CPLAT_APP_REPOS"] = ",".join(dict.fromkeys(repos))
    out["CPLAT_APP_CACHE"] = str(ds.unit_git_dir(worktree) / "cplat-app-token.json")
    out["PATH"] = os.pathsep.join([str(shim), *path])
    base = int(env.get("GIT_CONFIG_COUNT") or 0)
    out["GIT_CONFIG_COUNT"] = str(base + 2)
    out[f"GIT_CONFIG_KEY_{base}"] = HELPER_KEY
    out[f"GIT_CONFIG_VALUE_{base}"] = ""
    out[f"GIT_CONFIG_KEY_{base + 1}"] = HELPER_KEY
    out[f"GIT_CONFIG_VALUE_{base + 1}"] = f"!{shlex.join(cplat)} platform app git-credential"
    return out
