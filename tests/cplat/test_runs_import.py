"""Unit tests of `runs.import_records` (spec 265): a remote slot's records go into this machine's buffer and are flushed."""
import runs
from test_runs import attach, buffered_lines, clock, mem, store, stored  # noqa: F401  (fixtures and helpers)

SECRET = "GH_TOKEN=ghp_abc123abc123abc123abc123abc123"


def record(run_id="r1", **extra):
    return {"schema": 1, "run_id": run_id, "kind": "ship", "ended_at": "2026-10-24T08:00:00Z", "outcome": "done", **extra}


def test_imported_records_are_flushed_to_the_store(store):
    assert runs.import_records([record("r1"), record("r2")]) is None
    assert [r["run_id"] for r in stored(store)] == ["r1", "r2"]
    assert buffered_lines() == []


def test_a_second_import_of_the_same_record_does_not_duplicate_it(mem, monkeypatch):
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)   # no store: the records wait in the buffer
    runs.import_records([record("r1")])
    runs.import_records([record("r1", outcome="failed")])
    lines = buffered_lines()
    assert [i["run_id"] for i in lines] == ["r1"]
    assert lines[0]["outcome"] == "failed"


def test_items_without_a_string_run_id_and_kind_are_skipped(mem, monkeypatch):
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    runs.import_records(["x", 3, None, {"run_id": 5, "kind": "ship"}, {"run_id": "a"}, {"kind": "ship"}, record("ok")])
    assert [i["run_id"] for i in buffered_lines()] == ["ok"]


def test_nothing_to_import_returns_none_and_writes_nothing(mem, monkeypatch):
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    assert runs.import_records([]) is None
    assert buffered_lines() == []


def test_records_are_scrubbed_of_credentials(mem, monkeypatch):
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)
    runs.import_records([record("r1", note=f"failed with {SECRET}")])
    assert "ghp_abc123" not in buffered_lines()[0]["note"]


def test_a_failing_import_returns_the_warning_and_never_raises(mem, monkeypatch):
    monkeypatch.delenv("CPLAT_RUNS_REPO", raising=False)

    def boom(item):
        raise OSError("disk full")
    monkeypatch.setattr(runs, "_buffer_add", boom)
    line = runs.import_records([record("r1")])
    assert line is not None and line.startswith("WARNING: run record buffered locally")
