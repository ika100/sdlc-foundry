"""Settings files (spec 100, ADR-036): a project file and a user file with the same schema, both optional.

  <repo>/.platform-settings.yml                          committed, project-owned
  ${XDG_CONFIG_HOME:-~/.config}/sdlc-foundry/settings.yml   personal

`budget` (spec 102) is a map of per-ship limits `{minutes, invocations, reruns, cost}`, each a number or `off`; project over user.

`coordinator_model` is a model name (every workflow) or a map `{default: ..., <workflow>: ...}`. Precedence: the
`--model` flag, project (workflow, then general), user (workflow, then general), then `sonnet`. A model name is `sonnet`, `opus`,
`haiku` or a full model ID `claude-<…>` (spec 281), passed unchanged to `claude --model`.

`shape` (spec 123, ADR-056) is read by `declared_shape` only: the platform repo declares `shape: platform` in the committed
project file; the personal file may not have the key.

`failure_summary` (spec 108) is `on` (default) or `off`, read from the project file only; `off` restores the raw log tails.

`kube_contexts` (spec 201) is a map of cluster name to kube context name, project over user per key; it holds context names only,
never credentials. `kube_contexts(repo)` returns {} when unset.

`needs_info_close_days` (spec 177) is a whole number of days, at least 1 (default 14), read from the project file only: a
needs-info issue silent that long is proposed for closing.

`test_globs` (#1173) is a non-empty list of glob patterns, read from the project file only: where this repo's tests live, in
place of the shape's `test_globs` from shapes.yml (for example `[app/tests/**/*.py]` in a uv workspace). `test_globs(repo)`
returns None when unset; `spec.test_globs_source` resolves the effective globs.

`gate_capture` (spec 298) is a map `{owner, runner, docker_matrix}` read from the personal file only (it names an account; in the
project file it is an error): the account that holds the gate sample capture repos and the self-hosted runner label.
`gate_capture()` returns None when unset.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

import core
import model_ids
from core import PlatformError

MODELS = ("sonnet", "opus", "haiku")
DEFAULT_MODEL = "sonnet"
PROJECT_FILE = ".platform-settings.yml"


class ShapeDeclarationError(PlatformError):
    """An invalid `shape:` declaration (spec 123); callers that tolerate "no shape" must let it through."""


def user_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "sdlc-foundry" / "settings.yml"


def workflow_of(prompt: str) -> str | None:
    m = re.match(r"^/(?:[a-z0-9-]+:)?([a-z0-9-]+)", prompt.strip())
    return m.group(1) if m else None


def _check(value: object, where: str) -> str:
    if not (value in MODELS or (isinstance(value, str) and model_ids.is_full_id(value))):
        raise PlatformError(f"unknown coordinator model '{value}' in {where}: use sonnet, opus or haiku, "
                            "or a full model ID claude-<…> (for example claude-sonnet-4-5)")
    return value  # type: ignore[return-value]


def _read(path: Path) -> tuple[str | None, dict[str, str]]:
    """(general model, per-workflow models) of one file, every value validated."""
    if not path.is_file():
        return None, {}
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise PlatformError(f"{path} cannot be read: {e}") from None
    value = data.get("coordinator_model") if isinstance(data, dict) else None
    if value is None:
        return None, {}
    if isinstance(value, str):
        return _check(value, f"{path} (coordinator_model)"), {}
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        raise PlatformError(f"{path}: coordinator_model must be a model name or a map of model names")
    mapped = {k: _check(v, f"{path} (coordinator_model.{k})") for k, v in value.items()}
    return mapped.pop("default", None), mapped


def coordinator_model(repo: Path, prompt: str, flag: str | None) -> tuple[str, str]:
    """(model, source) for a headless run; raises PlatformError for an unknown name anywhere."""
    if flag is not None:
        _check(flag, "--model")
    files = [("project", *_read(repo / PROJECT_FILE)), ("user", *_read(user_file()))]
    if flag is not None:
        return flag, "flag"
    workflow = workflow_of(prompt)
    for source, general, by_workflow in files:
        hit = by_workflow.get(workflow) if workflow else None
        if hit or general:
            return (hit or general), source  # type: ignore[return-value]
    return DEFAULT_MODEL, "default"


def kube_context(repo: Path) -> tuple[str | None, str | None]:
    """(context, source) for commands that talk to the product's cluster when no --context is given: CPLAT_KUBE_CONTEXT,
    then `kube_context:` in the project file, then the user file; (None, None) when none is set. Never guessed."""
    env = os.environ.get("CPLAT_KUBE_CONTEXT", "").strip()
    if env:
        return env, "CPLAT_KUBE_CONTEXT"
    for source, path in (("project", repo / PROJECT_FILE), ("user", user_file())):
        if not path.is_file():
            continue
        try:
            data = yaml.safe_load(path.read_text())
        except (OSError, yaml.YAMLError) as e:
            raise PlatformError(f"{path} cannot be read: {e}") from None
        value = data.get("kube_context") if isinstance(data, dict) else None
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise PlatformError(f"{path}: kube_context must be the name of a kube context")
        return value.strip(), source
    return None, None


def kube_contexts_with_source(repo: Path) -> dict[str, tuple[str, str]]:
    """cluster -> (kube context, 'project settings' | 'user settings') from `kube_contexts:`; the project file wins per key."""
    out: dict[str, tuple[str, str]] = {}
    for source, path in (("user settings", user_file()), ("project settings", repo / PROJECT_FILE)):   # project read last: it wins
        if not path.is_file():
            continue
        data = _yaml(path)
        value = data.get("kube_contexts") if isinstance(data, dict) else None
        if value is None:
            continue
        if not isinstance(value, dict) or not all(
                isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in value.items()):
            raise PlatformError(f"{path}: kube_contexts must map cluster names to kube context names")
        for cluster, ctx in value.items():
            out[cluster] = (ctx.strip(), source)
    return out


def kube_contexts(repo: Path) -> dict[str, str]:
    """cluster -> kube context name from `kube_contexts:` of the project file over the user file (per key); {} when unset."""
    return {c: ctx for c, (ctx, _) in kube_contexts_with_source(repo).items()}


def record_kube_context(cluster: str, ctx: str) -> None:
    """Remember `kube_contexts.<cluster>: <ctx>` in the user file (spec 247, A10): a takeover proved that context reaches the cluster.
    The other keys stay; the file is created when missing."""
    path = user_file()
    data = _yaml(path) if path.is_file() else None
    data = data if isinstance(data, dict) else {}
    contexts = data.get("kube_contexts")
    contexts = dict(contexts) if isinstance(contexts, dict) else {}
    contexts[cluster] = ctx
    data["kube_contexts"] = contexts
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


BUDGET_KEYS = ("minutes", "invocations", "reruns", "cost")


def budget_defaults(repo: Path) -> dict:
    """Per-ship budget limits from the settings files (spec 102): project over user; a value is a number or None (off)."""
    out: dict = {}
    for path in (user_file(), repo / PROJECT_FILE):          # the project file is read last: it wins
        if not path.is_file():
            continue
        try:
            data = yaml.safe_load(path.read_text())
        except (OSError, yaml.YAMLError) as e:
            raise PlatformError(f"{path} cannot be read: {e}") from None
        block = data.get("budget") if isinstance(data, dict) else None
        if block is None:
            continue
        if not isinstance(block, dict):
            raise PlatformError(f"{path}: budget must be a map of {', '.join(BUDGET_KEYS)}")
        for key, value in block.items():
            if key not in BUDGET_KEYS:
                raise PlatformError(f"{path}: unknown budget limit '{key}'", hint="use " + ", ".join(BUDGET_KEYS))
            if value in ("off", None) or value is False:  # YAML 1.1 reads a bare `off` as False
                out[key] = None
            elif isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
                out[key] = value
            else:
                raise PlatformError(f"{path}: budget.{key} must be a number or off, got '{value}'")
    return out


def _yaml(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise PlatformError(f"{path} cannot be read: {e}") from None


def declared_shape(repo: Path) -> str | None:
    """The shape a repo declares in its committed project file (spec 123), or None; raises ShapeDeclarationError."""
    user = user_file()
    if user.is_file():
        data = _yaml(user)
        if isinstance(data, dict) and "shape" in data:
            raise ShapeDeclarationError(
                f"{user}: `shape` belongs in the repo's committed .platform-settings.yml, not in the personal settings file",
                hint="move or remove the `shape:` line; only the platform repo declares a shape")
    path = repo / PROJECT_FILE
    if not path.is_file():
        return None
    data = _yaml(path)
    if not isinstance(data, dict) or "shape" not in data:
        return None
    value = data["shape"]
    if isinstance(value, str) and value in [s["id"] for s in core.registry.load()]:
        raise ShapeDeclarationError(
            f"{path}: shape '{value}' cannot be declared: only 'platform' can be declared; a component repo's shape comes from "
            f"its .copier-answers.yml (for an existing repo: cplat adopt --type {value})")
    if not isinstance(value, str) or value not in core.registry.declared_ids():
        raise ShapeDeclarationError(
            f"{path}: unknown shape '{value}'; the shapes that can be declared are: {', '.join(core.registry.declared_ids())}",
            hint="fix or remove the `shape:` line in .platform-settings.yml")
    return value


def failure_summary(repo: Path) -> tuple[bool, str]:
    """`failure_summary: on|off` (spec 108) from the committed project file only: (on, reason); the reason is empty when on."""
    path = repo / PROJECT_FILE
    if not path.is_file():
        return True, ""
    data = _yaml(path)
    if not isinstance(data, dict) or "failure_summary" not in data:
        return True, ""
    value = data["failure_summary"]
    word = value.strip().lower() if isinstance(value, str) else value
    if word is False or word in ("off", "false"):    # YAML 1.1 reads a bare `off` as False
        return False, f"{PROJECT_FILE} failure_summary: off"
    if word is True or word in ("on", "true"):
        return True, ""
    raise PlatformError(f"{path}: failure_summary must be on or off, got '{value}'")


def docs_opt_out(repo: Path) -> bool:
    """`docs: none` (spec 261) in the committed project file turns the build's docs step off; absent is False, any other value an error."""
    path = repo / PROJECT_FILE
    if not path.is_file():
        return False
    data = _yaml(path)
    if not isinstance(data, dict) or "docs" not in data:
        return False
    value = data["docs"]
    if isinstance(value, str) and value.strip().lower() == "none":
        return True
    raise PlatformError(f"{path}: docs must be none, got '{value}'")


NEEDS_INFO_CLOSE_DAYS = 14


def needs_info_close_days(repo: Path) -> int:
    """`needs_info_close_days` (spec 177) from the committed project file only: days of silence before a needs-info issue is proposed for closing."""
    path = repo / PROJECT_FILE
    if not path.is_file():
        return NEEDS_INFO_CLOSE_DAYS
    data = _yaml(path)
    if not isinstance(data, dict) or "needs_info_close_days" not in data:
        return NEEDS_INFO_CLOSE_DAYS
    value = data["needs_info_close_days"]
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise PlatformError(f"{path}: needs_info_close_days must be a whole number of days, at least 1, got '{value}'")
    return value


def test_globs(repo: Path) -> list[str] | None:
    """`test_globs` (#1173) from the committed project file only: the repo's own test globs, or None when unset."""
    path = repo / PROJECT_FILE
    if not path.is_file():
        return None
    data = _yaml(path)
    if not isinstance(data, dict) or "test_globs" not in data:
        return None
    value = data["test_globs"]
    if not isinstance(value, list) or not value or not all(isinstance(g, str) and g.strip() for g in value):
        raise PlatformError(f"{path}: test_globs must be a non-empty list of glob patterns, got '{value}'",
                            hint="for example: test_globs: [\"app/tests/**/*.py\"]")
    return [g.strip() for g in value]


def _project_root() -> Path:
    here = Path.cwd()
    return next((p for p in (here, *here.parents) if (p / ".git").exists()), here)


def gate_capture() -> dict | None:
    """`gate_capture` (spec 298) from the personal file only: {owner, runner, docker_matrix}, or None when unset.

    The key names an account, so it is an error in the project file. `docker_matrix` defaults to `[{arch: amd64, runner: <runner>}]`.
    """
    project = _project_root() / PROJECT_FILE
    if project.is_file():
        found = _yaml(project)
        if isinstance(found, dict) and "gate_capture" in found:
            raise PlatformError(f"{project}: gate_capture names an account: move it to the personal settings file {user_file()}")
    path = user_file()
    if not path.is_file():
        return None
    data = _yaml(path)
    if not isinstance(data, dict) or "gate_capture" not in data:
        return None
    value = data["gate_capture"]
    where = f"{path}: gate_capture"
    if not isinstance(value, dict):
        raise PlatformError(f"{where} must be a map with owner and runner")
    for key in ("owner", "runner"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise PlatformError(f"{where}.{key} must be a non-empty string, got '{value.get(key)}'")
    matrix = value.get("docker_matrix")
    if matrix is None:
        matrix = [{"arch": "amd64", "runner": value["runner"].strip()}]
    ok = isinstance(matrix, list) and all(
        isinstance(m, dict) and all(isinstance(m.get(k), str) and m[k].strip() for k in ("arch", "runner")) for m in matrix)
    if not ok:
        raise PlatformError(f"{where}.docker_matrix must be a list of {{arch, runner}} string maps, got '{matrix}'")
    return {"owner": value["owner"].strip(), "runner": value["runner"].strip(), "docker_matrix": matrix}
