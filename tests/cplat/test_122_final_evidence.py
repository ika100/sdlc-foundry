"""Spec 122 final verification: finished runs link their evidence, releases carry dates, ask is read-only, smoke and triage are explained."""
import datetime
import json

import needs
import runlist
import runs

PR = {"number": 41, "url": "https://github.com/acme/shop-api/pull/41"}


def finished(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    rid = runs.start("ship", repo="acme/shop-api", spec="011-cart")
    for p in ("plan", "build", "pr", "land", "deploy", "done"):
        runs.phase(rid, p)
    return rid


def row(rid):
    return next(r for r in runlist.collect(30)["runs"] if r["run_id"] == rid)


def test_a_finished_run_has_its_merged_pr_and_ci_and_asks_gh_once(monkeypatch, tmp_path):  # AC-122.15, 39, 48
    rid = finished(monkeypatch, tmp_path)
    calls = []

    def lookup(repo, branch, state="all"):
        calls.append((repo, branch, state))
        return PR

    monkeypatch.setattr(runlist, "lookup_pr", lookup)
    r = row(rid)
    assert r["pr"] == PR and r["ci_url"] == PR["url"] + "/checks"
    assert calls == [("acme/shop-api", "feature/011-cart", "merged")]
    monkeypatch.setattr(runlist, "lookup_pr", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked again")))
    assert row(rid)["pr"] == PR
    assert (tmp_path / "cache" / "sdlc-foundry" / "console" / "prs.json").is_file()


def test_a_failing_gh_does_not_break_a_finished_run(monkeypatch, tmp_path):
    rid = finished(monkeypatch, tmp_path)
    monkeypatch.setattr(runlist, "lookup_pr", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("gh down")))
    assert row(rid)["pr"] is None


def test_releases_come_from_gh_with_their_date_within_the_period(monkeypatch):  # AC-122.48
    monkeypatch.setattr(runs, "utcnow", lambda: datetime.datetime(2026, 10, 27, tzinfo=datetime.timezone.utc))
    seen = []

    def gh(args):
        seen.append(args)
        return json.dumps([{"tagName": "v1.4.0", "publishedAt": "2026-10-20T10:00:00Z"},
                           {"tagName": "v0.1.0", "publishedAt": "2025-01-01T10:00:00Z"}])

    monkeypatch.setattr(needs, "gh", gh)
    out = needs._releases({"shop-api": "acme/shop-api"}, 90)
    assert seen[0][:4] == ["release", "list", "-R", "acme/shop-api"] and "url" not in seen[0][-1]   # gh release list has no url field (J20)
    assert out == [{"repo": "acme/shop-api", "component": "shop-api", "tag": "v1.4.0", "published_at": "2026-10-20T10:00:00Z",
                    "url": "https://github.com/acme/shop-api/releases/tag/v1.4.0"}]


def test_a_smoke_that_did_not_run_keeps_its_reason():  # AC-122.33
    rec = {"smoke": {"outcome": "not-run", "reason": "no dev instance reachable"}, "repo": "acme/shop-api"}
    assert runlist._smoke(rec)["dev"] == {"result": "not-run", "instance": "shop-api/dev", "reason": "no dev instance reachable"}


SMOKE_BODY = """## Reason
Smoke red in staging: tests/smoke/test_cart.py::test_total_AC-011.3

## Command and phase
- command: `cplat component ship deploy`
- phase: `deploy`

## Evidence
```text
GET /cart 200
AssertionError: 41 != 42
```

## Smoke
- spec: 011-cart
- image: sha-abc
- environment: staging
- base URL: http://x
- failure class: product-bug
- failing tests:
  - tests/smoke/test_cart.py::test_total_AC-011.3

## Run
- run id: r1

Signature: smoke:0123456789abcdef"""

ALERT_BODY = """## Alert
- alert: Checkout5xx
- severity: critical
- environment: prod
- service: shop-api

## Summary
Error ratio above 5 percent

## Query
```promql
x
```
_Filed automatically by the alert poll (spec 092). Secrets were removed. Route it with /issue:triage._

Signature: alert:0123456789abcdef"""


def test_triage_detail_of_a_smoke_failure_and_an_alert():  # AC-122.33
    smoke = needs.triage_detail({"triage", "smoke-failure"}, SMOKE_BODY)
    assert smoke["test"] == "tests/smoke/test_cart.py::test_total_AC-011.3" and smoke["criterion"] == "AC-011.3"
    assert smoke["error"] == "AssertionError: 41 != 42" and "product-bug" in smoke["diagnosis"]
    alert = needs.triage_detail({"triage", "alert"}, ALERT_BODY)
    assert alert["check"] == "Checkout5xx" and alert["error"] == "Error ratio above 5 percent" and "critical" in alert["diagnosis"]
    assert needs.triage_detail({"triage"}, "whatever") == {}


def test_triage_items_carry_the_detail(monkeypatch):  # AC-122.33
    issue = {"number": 57, "title": "Smoke red", "createdAt": "2026-10-20T08:00:00Z", "url": "u", "labels": [{"name": "triage"}, {"name": "smoke-failure"}],
             "body": SMOKE_BODY}
    monkeypatch.setattr(needs, "gh", lambda args: json.dumps([issue]))
    [item] = needs._triage("acme/shop-api")
    assert item["object"]["detail"]["criterion"] == "AC-011.3"



