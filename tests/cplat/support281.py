"""Spec 281: records and seams shared by the model-gate acceptance tests (not a test module)."""
OLD = "claude-sonnet-4-5-20250929"
NEW = "claude-sonnet-4-6-20260301"
OPUS_ID = "claude-opus-4-5-20251101"
HAIKU_ID = "claude-haiku-4-5-20251001"


def ids(coordinator=None, **subagents):
    """The `model_ids` shape of a record: subagent roles are written with `_` for `:` (svc_coder -> svc:coder)."""
    return {"coordinator": coordinator, "subagents": {k.replace("_", ":", 1): v for k, v in subagents.items()}}


def base_bench(workflow, model_ids=None, tokens=1_000_000, version="1.0.0", ended="2026-11-07T10:00:00Z"):
    """A `done` benchmark record of the release REF (no `plugins` entry, like spec 151's `baseline`)."""
    return {"kind": "benchmark", "outcome": "done", "platform_version": version, "run_id": f"base-{workflow}-{tokens}",
            "started_at": ended, "ended_at": ended, "usage": {"totals": {"input": tokens}},
            "benchmark": {"workflow": workflow, **({"model_ids": model_ids} if model_ids else {})}}


def real_run(model_ids, ended="2026-12-01T10:00:00Z", run_id="real-1", version="1.0.1", kind="ship"):
    """A real (not benchmark) run record whose usage carries model IDs."""
    return {"kind": kind, "outcome": "done", "platform_version": version, "run_id": run_id, "started_at": ended,
            "ended_at": ended, "usage": {"totals": {"input": 10}, "model_ids": model_ids}}


def new_bench(workflow, commit, model_ids, outcome="done", tokens=1_200_000, version="1.0.1", dirty=False,
              ended="2026-12-02T10:00:00Z"):
    """A benchmark record of this checkout's plugins tree (`commit`) that ran on `model_ids`."""
    return {"kind": "benchmark", "outcome": outcome, "platform_version": version, "run_id": f"new-{workflow}-{commit[:4]}",
            "started_at": ended, "ended_at": ended, "usage": {"totals": {"input": tokens}, "model_ids": model_ids},
            "benchmark": {"workflow": workflow, "plugins": {"commit": commit, "dirty": dirty}, "model_ids": model_ids}}


GRADE = {"passed": 3, "total": 3, "failing": [], "commit": "a" * 40, "error": None}     # a `benchmark.grade` (spec 286)


def graded_bench(*args, **kw):
    """`new_bench` of a graded run: the gate counts `quick-task`, `build` and `ship` records with a `benchmark.grade` only."""
    rec = new_bench(*args, **kw)
    rec["benchmark"] = {**rec["benchmark"], "grade": GRADE}
    return rec


def inject(monkeypatch, recs):
    """`evalgate.main` reads its records through `evalgate.gate`: run the real gate on `recs` instead of the run store."""
    import evalgate
    real = evalgate.gate
    monkeypatch.setattr(evalgate, "gate", lambda repo, base=None, workflows=None, **kw: real(repo, base, workflows, records=lambda d: recs))
