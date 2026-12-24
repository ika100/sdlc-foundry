"""JSON fixtures of the cplat producers (not a test module, never collected).

Contract: docs/specs/122-a-local-console-shows-the-system-and-what/design.md (JSON shapes of `needs`, `runs`, `status`,
`model show`, `specs` and `doctor`). Everything is built in memory or from files the test writes: no network."""
import contextlib
import io
import json
from pathlib import Path

from system_fixtures import rich5, write_system

STAGES = ("Issue", "Spec", "Plan", "Build", "Land", "Dev", "Staging", "Prod")


def model_json(tmp_path: Path) -> dict:
    """A real `cplat model show --json` (schema 2) of the rich5 system."""
    import cplat
    d = tmp_path / "model-src"
    write_system(d, rich5())
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        assert cplat.main(["model", "show", "--json", "--repo-dir", str(d)]) == 0
    return json.loads(buf.getvalue())


def cell(version, state, **kw):
    return {"tag": version, "ci": "ok", "argo": "Synced/Healthy", "pin_pr": None, "version": version, "state": state,
            "digest": "sha256:" + "a" * 8, "release": version, **kw}


def status_json() -> dict:
    return {
        "system": "shop", "environments": ["dev", "staging", "prod"],
        "environment_rules": [{"name": "dev", "promote": None, "policy": "audit"},
                              {"name": "staging", "promote": "after-dev-smoke", "policy": "audit"},
                              {"name": "prod", "promote": "manual", "policy": "enforce"}],
        "rows": [
            {"component": "shop-api", "type": "service", "platform": "5.0.0", "release_candidate": None,
             "cells": {"dev": cell("1.4.0", "healthy"), "staging": cell("1.4.0", "verified"), "prod": cell("1.3.0", "healthy")}},
            {"component": "shop-web", "type": "website", "platform": "5.0.0", "release_candidate": None,
             "cells": {"dev": cell("1.0.0", "healthy"), "staging": cell("1.0.0", "NOT VERIFIED"), "prod": None}},
        ],
        "libraries": [{"component": "shop-lib", "used_by": ["shop-api"]}],
        "resources": [{"resource": "postgres", "cells": {"dev": {"argo": "Synced/Healthy", "state": "healthy"}, "staging": None, "prod": None}}],
        "unavailable": [],
    }


def need(kind, spec="012-checkout", repo="acme/shop-api", since="2026-10-25T08:00:00Z", reason="r", **kw):
    stage = {"answer": "Spec", "approve": "Spec", "escalation": "Build", "promote": "Prod", "triage": "Issue"}[kind]
    obj = {"type": "spec", "repo": repo, "spec": spec, "run_id": None, "issue": None, "component": None, "version": None, "pr": 41,
           "url": f"https://github.com/{repo}/pull/41"}
    obj.update(kw.pop("object", {}))
    item = {"id": f"{kind}:{repo}:{spec}", "kind": kind, "stage": stage, "object": obj, "since": since, "reason": reason,
            "command": f"/component:spec approve {spec[:3]}", "cwd_repo": repo, "consequence": {}, "way_back": {}}
    item.update(kw)
    return item


def needs_json() -> dict:
    return {"schema": 1, "system": "shop", "read_at": "2026-10-26T08:00:00Z", "unavailable": [], "items": [
        need("triage", spec="57", since="2026-10-20T08:00:00Z", reason="alert: checkout 5xx", object={"type": "issue", "issue": 57, "spec": None},
             command="/issue:triage 57"),
        need("escalation", spec="011-cart", since="2026-10-22T08:00:00Z", reason="3 CI fix rounds without progress",
             object={"type": "run", "run_id": "20261022T070000Z-1a2b3c4d", "spec": "011-cart"}, command="/component:ship 011",
             consequence={"branch": "feature/011-cart", "pr": 41, "deployed": False},
             way_back={"text": "Stopping keeps the branch and pull request #41; nothing was deployed."}),
        need("answer", spec="012-checkout", since="2026-10-23T08:00:00Z", reason="draft with 2 open questions",
             command="/component:spec --amend 012 <answers>", consequence={"questions": 2}, way_back=None),
        need("approve", spec="013-search", since="2026-10-24T08:00:00Z", reason="draft without open questions; spec check passes",
             command="/component:spec approve 013",
             consequence={"repos": ["acme/shop-api"], "unattended": ["Plan", "Build", "Land", "Dev", "Staging"],
                          "estimate": {"cost_usd": 4.2, "minutes": 55, "runs": 5}},
             way_back={"text": "The run can be paused at any stage; nothing reaches prod without you."}),
        need("promote", spec="shop-api-1.4.0", since="2026-10-25T09:00:00Z", reason="1.4.0 verified in staging; prod runs 1.3.0",
             object={"type": "release", "spec": None, "component": "shop-api", "version": "1.4.0"},
             command="/instance:promote shop-api --to prod --version 1.4.0",
             consequence={"from": "1.3.0", "to": "1.4.0", "specs": ["012-checkout"], "criteria": 7, "commits": 23,
                          "migrations": [{"file": "migrations/versions/0005.py", "additive": False}],
                          "digest": "sha256:aaaa", "verified_digest": "sha256:aaaa", "digest_matches": True},
             way_back={"command": "/instance:promote shop-api --to prod --version 1.3.0", "warning": "migration 0005.py is not additive"}),
    ]}


def run_row(spec="011-cart", repo="acme/shop-api", phase="build", **kw):
    row = {"run_id": "20261022T070000Z-1a2b3c4d", "kind": "ship", "level": "component", "spec": spec, "repo": repo, "parent": None,
           "children": [], "phase": phase, "stopped_in": None, "stage": "Build", "stopped": False, "active": True,
           "started_at": "2026-10-22T07:00:00Z", "ended_at": None, "outcome": None, "escalation": None, "failure": None,
           "budget": {"used": {"minutes": 42, "invocations": 17, "reruns": 1, "cost": 3.1},
                      "limit": {"minutes": 180, "invocations": 60, "reruns": 6, "cost": 15}, "exhausted": None},
           "activity": [{"at": "2026-10-22T07:30:00Z", "agent": "svc:coder", "text": "merged t3"}],
           "session_id": "sess-1", "repo_dir": "/tmp/clone", "pr": {"number": 41, "url": f"https://github.com/{repo}/pull/41"},
           "ci_url": "https://github.com/acme/shop-api/actions/runs/9", "image": None, "smoke": {"dev": None, "staging": None}}
    row.update(kw)
    return row


def runs_json() -> dict:
    stopped = run_row(phase="escalated", stopped_in="build", stage="Build", stopped=True, active=False, outcome="escalated",
                      ended_at="2026-10-22T09:00:00Z",
                      escalation={"reason": "3 CI fix rounds without progress", "cause": "code", "summary": "CI stayed red after three fix rounds."},
                      failure={"check": "tests", "test": "tests/test_cart.py::test_total", "criterion": "AC-011.3",
                               "error": "AssertionError: 41 != 42", "excerpt": ["E   AssertionError"], "log": "/tmp/log", "diagnosis": "rounding in total()"})
    going = run_row(spec="014-wishlist", phase="pr", stage="Land", run_id="20261026T070000Z-aaaa1111")
    return {"schema": 1, "read_at": "2026-10-26T08:00:00Z", "store": {"state": "ok", "detail": "acme/runs"}, "runs": [going, stopped]}


def spec_row(sid="012-checkout", status="draft", **kw):
    row = {"id": sid, "title": "Checkout", "status": status, "priority": "P2", "acs": 2, "open_questions": 0, "level": "component",
           "path": f"docs/specs/{sid}/spec.md", "tracks": [57], "parent": None,
           "criteria": [{"id": "AC-012.1", "text": "Given a cart, when paid, then a receipt is sent.", "smoke": False,
                         "tests": ["tests/test_cart.py"], "verdict": "met"},
                        {"id": "AC-012.2", "text": "Given a cart, when listed, then the total shows.", "smoke": True,
                         "tests": [], "verdict": "not judged"}],
           "questions": [], "check": {"ok": True, "errors": []}, "slices": [], "contract_change": "POST /cart", "draft_pr": None}
    row.update(kw)
    return row


def specs_json() -> list:
    q2 = [{"text": "Should a user be limited?", "options": ["50 per user", "no limit"], "answered": False},
          {"text": "Which currency?", "options": ["EUR", "USD"], "answered": False}]
    return [spec_row("012-checkout", "draft", open_questions=2, questions=q2, check={"ok": True, "errors": []}),
            spec_row("013-search", "draft", title="Search", criteria=[]),
            spec_row("014-wishlist", "building", title="Wishlist"),
            spec_row("015-export", "approved", title="Export"),
            spec_row("016-bad", "draft", title="Broken", check={"ok": False, "errors": ["AC-016.1 has no test"]})]


def doctor_json(missing=()) -> list:
    rows = [{"status": "ok", "name": "git", "detail": "/usr/bin/git", "fix": None}]
    fixes = {"claude": "install Claude Code: https://docs.anthropic.com/claude-code", "gh": "run: gh auth login",
             "kube:prod": "kubectl config use-context <prod-context>"}
    for m in missing:
        rows.append({"status": "warn", "name": m, "detail": "not available", "fix": fixes[m]})
    return rows


def default_sources(tmp_path: Path) -> dict:
    return {"model": model_json(tmp_path), "status": status_json(), "needs": needs_json(), "runs": runs_json(),
            "specs:acme/shop-api": specs_json(), "doctor": doctor_json()}
