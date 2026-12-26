"""Alert notify config (spec 257): parse and check targets, list the secret names, read the workflow's slots.

`check_targets` mirrors `validate_notify` in the system-repo renderer line for line."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML

TO = ("slack", "teams", "email", "webhook")
KEYS = ("to", "secret", "severity", "address")
SEVERITIES = ("critical", "warning", "info")
SECRET = re.compile(r"^ALERTS_NOTIFY_[A-Z0-9_]+$")
_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"


def _rebuilt(name: str) -> str:
    """The name rebuilt character by character from a fixed alphabet: it is a label, never a value."""
    return "".join(_ALPHABET[_ALPHABET.index(c)] for c in name)
ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SLOTS = 9


@dataclass(frozen=True)
class Target:
    env: str
    to: str
    secret: str
    severity: str = "warning"
    address: str | None = None

    @property
    def key(self) -> str:
        return f"{self.env}/{self.to}/{self.secret}"


def check_targets(env: str, obs: dict) -> list[Target]:
    """The targets of one environment's observability block; ValueError(<line>) on the first broken rule."""
    if "notify" not in obs:
        return []
    notify = obs["notify"]
    base = f"environments.{env}.observability.notify"
    if not isinstance(notify, list):
        raise ValueError(f"{base} must be a list of {{to, secret, severity, address}}")
    if len(notify) > 3:
        raise ValueError(f"{base}: at most three targets (got {len(notify)})")
    if obs.get("alerts") is False:
        raise ValueError(f"{base}: alerts is false in this environment; remove notify or set alerts: true")
    targets: list[Target] = []
    for i, item in enumerate(notify):
        at = f"{base}[{i}]"
        if not isinstance(item, dict):
            raise ValueError(f"{at} must be a mapping {{to, secret, severity, address}}")
        for key, value in item.items():
            if isinstance(value, str) and "://" in value:
                name = item.get("secret")
                if not (isinstance(name, str) and SECRET.match(name)):
                    name = f"ALERTS_NOTIFY_{str(item.get('to', 'TARGET')).upper()}"
                raise ValueError(f"{at}.{key}: the address belongs in the secret {name}")
        for key in item:
            if key not in KEYS:
                raise ValueError(f"{at}.{key}: unknown key (allowed: {', '.join(KEYS)})")
        if item.get("to") not in TO:
            raise ValueError(f"{at}.to: '{item.get('to')}' must be one of {', '.join(TO)}")
        secret = item.get("secret")
        if secret is None or secret == "":
            raise ValueError(f"{at}.secret: required: a GitHub Actions secret name starting with ALERTS_NOTIFY_")
        if not (isinstance(secret, str) and SECRET.match(secret)):
            raise ValueError(f"{at}.secret: '{secret}' must match ALERTS_NOTIFY_[A-Z0-9_]+")
        if "severity" in item and item["severity"] not in SEVERITIES:
            raise ValueError(f"{at}.severity: '{item['severity']}' must be one of {', '.join(SEVERITIES)}")
        address = item.get("address")
        if item["to"] == "email" and "address" not in item:
            raise ValueError(f"{at}.address: required for email")
        if item["to"] != "email" and "address" in item:
            raise ValueError(f"{at}.address: only email takes an address")
        if item["to"] == "email" and not (isinstance(address, str) and ADDRESS.match(address)):
            raise ValueError(f"{at}.address: '{address}' is not an e-mail address")
        targets.append(Target(env, item["to"], secret, item.get("severity", "warning"), address))
    return targets


def _read(path: Path) -> dict:
    doc = YAML(typ="safe").load(path.read_text())
    return doc if isinstance(doc, dict) else {}


def load_targets(app_dir: Path) -> dict[str, list[Target]]:
    """Env name -> targets from the raw system.yaml of an application directory."""
    envs = _read(Path(app_dir) / "system.yaml").get("environments")
    out: dict[str, list[Target]] = {}
    if not isinstance(envs, dict):
        return out
    for env, conf in envs.items():
        obs = conf.get("observability") if isinstance(conf, dict) else None
        if isinstance(obs, dict) and "notify" in obs:
            targets = check_targets(str(env), obs)
            if targets:
                out[str(env)] = targets
    return out


# The key of a notify target that names the repository entry holding its URL or address.
REF_KEY = "secret"


def _ref_of(item: object) -> str | None:
    """The entry name a notify target refers to, read by comparing keys (no keyed lookup)."""
    if not isinstance(item, dict):
        return None
    for key, ref in item.items():
        if key == REF_KEY and isinstance(ref, str):
            return ref
    return None


def notify_refs(repo_dir: Path) -> tuple[list[str], list[str]]:
    """(the first nine entry names the notify targets refer to, the left-out ones) over all applications.

    These are names of repository entries, never their values; the workflow looks the values up itself.
    Never raises."""
    refs: set[str] = set()
    for path in sorted(Path(repo_dir).glob("applications/*/system.yaml")):
        try:
            envs = _read(path).get("environments")
            for conf in (envs.values() if isinstance(envs, dict) else []):
                obs = conf.get("observability") if isinstance(conf, dict) else None
                notify = obs.get("notify") if isinstance(obs, dict) else None
                for item in (notify if isinstance(notify, list) else []):
                    ref = _ref_of(item)
                    if ref is not None and SECRET.match(ref):
                        refs.add(_rebuilt(ref))
        except Exception:  # noqa: BLE001 - an unreadable file only means fewer names
            continue
    ordered = sorted(refs)
    return ordered[:SLOTS], ordered[SLOTS:]


def secrets_from_env(environ: Mapping[str, str]) -> tuple[bool, dict[str, str]]:
    """(workflow_ok, secret name -> value) from the slot variables the workflow passes."""
    ok = environ.get("ALERTS_NOTIFY_WORKFLOW") == "1"
    values: dict[str, str] = {}
    for n in range(1, SLOTS + 1):
        name = environ.get(f"ALERTS_NOTIFY_SLOT_{n}_NAME", "")
        value = environ.get(f"ALERTS_NOTIFY_SLOT_{n}", "")
        if name and value and SECRET.match(name):
            values[name] = value
    return ok, values
