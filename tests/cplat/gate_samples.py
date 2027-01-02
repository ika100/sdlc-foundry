"""Captured gate samples (spec 236, AC-236.7; not a test module, never collected).

`load` and `load_json` return a sample of tests/cplat/fixtures/gates/. A sample captured before the template workflow last
changed fails the test with its name and the recapture command, so a reader is never tested against outputs of an older
workflow. `stale()` names every such sample. The samples come from `scripts/gate-samples.py capture`."""
import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
GATES = ROOT / "tests" / "cplat" / "fixtures" / "gates"
RECAPTURE = ("cplat platform gate-samples refresh (or: uv run scripts/gate-samples.py capture --repo <owner/repo> "
             "--commit <sha> --tag <vX.Y.Z>)")


def _manifest() -> dict:
    return yaml.safe_load((GATES / "manifest.yml").read_text())


def _current(m: dict) -> str:
    return hashlib.sha256((ROOT / m["template_workflow"]).read_bytes()).hexdigest()


def stale() -> list[str]:
    """The names of every sample whose workflow hash differs from the current template workflow."""
    m = _manifest()
    now = _current(m)
    return [n for n, s in (m.get("samples") or {}).items() if s.get("template_sha256") != now]


def load(name: str) -> str:
    import pytest
    m = _manifest()
    s = (m.get("samples") or {}).get(name)
    if s is None:
        pytest.fail(f"gate sample {name} is not in {GATES / 'manifest.yml'}; capture: {RECAPTURE}")
    if s.get("template_sha256") != _current(m):
        pytest.fail(f"gate sample {name} is stale: {m['template_workflow']} changed since its capture "
                    f"(platform {s.get('platform_version')}); recapture: {RECAPTURE}")
    return (GATES / name).read_text()


def load_json(name: str) -> object:
    return json.loads(load(name))
