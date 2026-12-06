"""#1216 (journey 34): the prod PR said "no staging smoke record" although the staging smoke had passed and was recorded.

The staging preview read the evidence before the staging smoke existed and kept "staging: none" for 30 minutes (#1196's
reuse); the prod preview and its `--pr` reused it, even after `cplat instance verify staging` recorded a green smoke.

- A read without a green dev and staging smoke is never kept: the next summary reads the store again.
- A new ship or verify record of the repo drops the kept read, so a newer (here red) smoke is seen.
- A green read is still reused by the `--pr` that follows the preview (#1196).

Seams: `evidence.open_store`, `runs.flush` (the record stays in this machine's buffer, which the evidence reads too), the
fixtures of spec 093's tests."""
import types

import evidence
import runs
import smoke
from test_staging_093_evidence import E, GREEN, dev_rec, ev, stg, summary  # noqa: F401  (ev: pytest fixture)


class CountingStore:
    def __init__(self, records):
        self.records, self.reads = records, 0

    def read(self, days, deadline=None):
        import json
        self.reads += 1
        return [(p, json.dumps(r)) for p, r in self.records.items()]


class Res:
    def __init__(self, outcome="passed"):
        self.outcome, self.ok, self.env = outcome, outcome == "passed", "staging"

    def section(self):
        return {"env": "staging", "outcome": self.outcome, "passed": 3 if self.ok else 2, "failed": 0 if self.ok else 1,
                "skipped": 0, "total": 3, "failing": [] if self.ok else ["t::a"], "reason": None}


def setup(monkeypatch, records):
    store = CountingStore(records)
    monkeypatch.setattr(evidence, "open_store", lambda slug: store)
    monkeypatch.setattr(runs, "flush", lambda **kw: types.SimpleNamespace(detail=None, problem=None))   # no network
    monkeypatch.setattr(smoke.runs, "repo_slug", lambda repo: "acme/shop-api")
    return store


def test_a_staging_smoke_recorded_after_the_preview_is_seen_by_the_pr(ev, monkeypatch, tmp_path):
    store = setup(monkeypatch, {"runs/2026/10/24/r1.json": dev_rec("r1", f"sha-{E}")})   # dev smoke only
    first = summary()                                       # the preview, before any staging smoke
    assert first.staging["outcome"] is None and "no staging smoke record" in first.lines()[0]
    assert smoke.record(tmp_path, Res(), f"sha-{E}", None)  # `cplat instance verify staging`
    s = summary()                                           # the `--pr` run
    assert s.staging["outcome"] == "passed" and s.warning is None
    assert store.reads == 2


def test_a_preview_without_a_staging_record_is_read_again_even_without_a_new_record(ev, monkeypatch):
    records = {"runs/2026/10/24/r1.json": dev_rec("r1", f"sha-{E}")}
    store = setup(monkeypatch, records)
    assert summary().staging["outcome"] is None
    records["runs/2026/10/24/v1.json"] = {"run_id": "v1", "kind": "verify", "repo": "acme/shop-api", "outcome": "done",
                                         "ended_at": "2026-10-24T18:41:40Z", "smoke": stg("passed", f"sha-{E}", at="2026-10-24T18:41:40Z")}
    assert summary().staging["outcome"] == "passed" and store.reads == 2


def test_a_new_verify_record_drops_a_kept_green_read(ev, monkeypatch, tmp_path):
    store = setup(monkeypatch, dict(GREEN))
    assert summary().warning is None
    assert summary().warning is None and store.reads == 1   # #1196: the green read is reused
    smoke.record(tmp_path, Res("failed"), f"sha-{E}", None)  # a newer, red staging smoke
    s = summary()
    assert store.reads == 2 and s.staging["outcome"] == "failed" and s.warning


def test_a_record_of_another_repo_keeps_the_read(ev, monkeypatch, tmp_path):
    store = setup(monkeypatch, dict(GREEN))
    summary()
    monkeypatch.setattr(smoke.runs, "repo_slug", lambda repo: "acme/other")
    smoke.record(tmp_path, Res(), f"sha-{E}", None)
    summary()
    assert store.reads == 1
