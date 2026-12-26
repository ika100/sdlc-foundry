"""#1698: the repo variable PIN_DEV=off stops the automatic dev pin; `cplat platform doctor` names the switch."""
from pathlib import Path

import pytest

import doctor
import ship
from support_248 import component_repo

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
SHAPES = ("service-python", "service-go", "service-dotnet", "service-java", "service-typescript", "web-nextjs")
NOTICE = "PIN_DEV is off: dev is not pinned automatically"


@pytest.mark.parametrize("shape", SHAPES)
def test_every_pin_dev_dispatch_step_has_the_switch(shape):
    text = (TEMPLATES / shape / ".github/workflows/ci.yml").read_text()
    steps = text.split("- name: Dispatch pin-dev to the system repo")[1:]
    assert steps
    for step in steps:
        step = step.split("\n      - ")[0]
        assert "vars.PIN_DEV" in step
        run = step.split("run: |", 1)[1]
        assert run.lstrip().startswith('if [ "$PIN_DEV" = "off" ]; then')
        assert NOTICE in run.split("fi", 1)[0]
        assert "exit 0" in run.split("fi", 1)[0]


def test_doctor_names_the_switch_and_accepts_it(tmp_path, monkeypatch):
    svc = component_repo(tmp_path, "shop-api", "service-go")
    monkeypatch.setattr(ship, "secret_names", lambda r: [])
    monkeypatch.setattr(ship, "gh", lambda args, **kw: "")
    rows = doctor.check_gitops_token(svc)
    assert rows[0]["status"] == "fail" and "PIN_DEV --body off" in rows[0]["fix"]
    monkeypatch.setattr(ship, "gh", lambda args, **kw: "off\n")
    rows = doctor.check_gitops_token(svc)
    assert rows[0]["status"] == "warn" and "PIN_DEV" in rows[0]["detail"]
