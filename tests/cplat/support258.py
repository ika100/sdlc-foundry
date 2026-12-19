"""Shared helpers of the spec 258 acceptance tests (not a test module, never collected).

Contract: docs/specs/258-a-component-runs-on-a-schedule-as-a/design.md. A system with the scheduled component `report` next to the plain
`api`, built from the spec 114 fixtures. Nothing here touches the network or a cluster."""
import copy

from system_fixtures import mod, tiny

CRON = "0 3 * * *"
LINE = "report: no URL (scheduled), smoke skipped"


def doc_with_job(**inst) -> dict:
    """`api` (a Deployment) and `report` (scheduled at 03:00 UTC) in dev, staging and prod; `inst` overrides report's instances (staging=..., prod=...)."""
    doc = tiny()
    doc["environments"]["staging"] = {"host": "{component}.{system}.example.com"}
    doc["components"]["report"] = {"type": "service", "lang": "python", "repo": "acme/report", "image": "ghcr.io/acme/report", "schedule": CRON,
                                   "user": 65532, "instances": {"dev": {}, "staging": {}, "prod": {}}}
    doc["components"]["report"]["instances"].update(copy.deepcopy(inst))
    return doc


def need(obj, name: str):
    """`obj.name`, or a failed assertion that names the missing attribute (the behaviour is missing, the test is not wrong)."""
    assert hasattr(obj, name), f"{type(obj).__name__} has no {name!r}"
    return getattr(obj, name)


def built(doc=None):
    return mod("model").build(doc or doc_with_job(), "shop")
