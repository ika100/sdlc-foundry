"""`localcluster`: the kube context of the local k3d cluster that runs a system (#1691).

Since 6.0 a cluster repo's `cluster-up` names the local cluster after the cluster repo (`k3d-<cluster repo>-local`), so the name no
longer follows from the system. `context` takes `k3d-<system>-local` when it exists, else the one local k3d context whose Argo CD
holds the application `<system>-root`. None when no context or more than one fits: never guessed. Answers are kept for one `cplat` call.
"""
from __future__ import annotations

import subprocess

TIMEOUT_S = 5
_CACHE: dict[tuple[str, frozenset[str]], str | None] = {}


def reset() -> None:
    _CACHE.clear()


def _kubectl(args: list[str]) -> str | None:
    """stdout of one kubectl call, None on any failure (tests replace this)."""
    try:
        p = subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=TIMEOUT_S + 2, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def contexts() -> set[str]:
    return {ln.strip() for ln in (_kubectl(["config", "get-contexts", "-o", "name"]) or "").splitlines() if ln.strip()}


def _runs(ctx: str, system: str) -> bool:
    out = _kubectl(["--context", ctx, "-n", "argocd", "get", "applications.argoproj.io", f"{system}-root", "--ignore-not-found",
                    "-o", "name", f"--request-timeout={TIMEOUT_S}s"])
    return bool(out and out.strip())


def context(system: str | None, known: set[str] | None = None) -> str | None:
    """The kube context of `system`'s local cluster; `known`: the kubeconfig's context names when the caller has them."""
    if not system:
        return None
    known = contexts() if known is None else known
    own = f"k3d-{system}-local"
    if own in known:
        return own
    local = frozenset(c for c in known if c.startswith("k3d-"))
    if not local:
        return None
    key = (system, local)
    if key not in _CACHE:
        hits = [c for c in sorted(local) if _runs(c, system)]
        _CACHE[key] = hits[0] if len(hits) == 1 else None
    return _CACHE[key]
