"""Spec 261: the docs step is measured, and a journey over the kill threshold without correct docs opens an issue (AC-261.12, AC-261.13).

Seams: as in the spec 099/108 benchmark tests (`runs_bench._children` and `runs_usage.for_run` replaced, the headless run faked, the
`world` fixture) and the spec 181 journey tests (synthetic transcripts and run records, `gh` a script on PATH, `feedback.create_issue`
replaced). The step is found by the window of the `build:docs` phase of the child build records. Contract: design.md, "Benchmark and
journey records"."""
from __future__ import annotations

import json
import re

import pytest

import feedback
import journey_measure
import runs
import runs_bench
import runs_usage
from journey181_support import Transcript, run_record, system_ship, world as journey_world  # noqa: F401  (fixture)
from test_136_journey_report import journey, times
from test_865_measure_repo_sessions import coordinator, u
from test_runs import buffered_lines, clock, mem, store, stored  # noqa: F401  (fixtures)
from test_runs_usage_bench import benchmark_records, world  # noqa: F401  (fixtures)
from usage_support import projects  # noqa: F401

DOCS_A, DOCS_B = "2026-12-20T10:10:00Z", "2026-12-20T10:11:30Z"


def counts(i=0, o=0, cr=0, cw=0, cost=0.0):
    return {"input": i, "output": o, "cache_read": cr, "cache_write": cw, "cost_usd": cost}


# ---------------- AC-261.12: the benchmark record ----------------

def bench_world(world, monkeypatch, *, docs: bool):  # noqa: F811
    phases = [{"name": "build:tests", "started_at": "2026-12-20T10:00:00Z", "ended_at": DOCS_A}]
    if docs:
        phases.append({"name": "build:docs", "started_at": DOCS_A, "ended_at": DOCS_B})
    child = {"run_id": "child-1", "kind": "build", "phases": phases}
    monkeypatch.setattr(runs_bench, "_children", lambda rid: {"child-1": child})

    def for_run(rec, *, ended_at, **kw):
        if docs and rec.get("started_at") == DOCS_A:        # the usage window of the docs phase
            return {"totals": counts(3000, 1000, 5000, 1000, 0.25), "price_table": "test-prices"}
        return {"totals": counts(100_000, 20_000, 170_000, 10_000, 3.0), "price_table": "test-prices"}
    monkeypatch.setattr(runs_usage, "for_run", for_run)
    return world


def test_the_benchmark_record_shows_the_steps_tokens_time_and_share(world, store, monkeypatch, capsys):  # AC-261.12
    bench_world(world, monkeypatch, docs=True)
    assert runs.main(["benchmark", "build"]) == 0
    (r,) = benchmark_records(store)
    assert "docs_step" in r["benchmark"]
    step = r["benchmark"]["docs_step"]
    assert step == {"ran": True, "tokens": 10_000, "cost_usd": "0.25", "duration_s": 90.0, "share": 0.033}
    assert re.search(r"^  docs step: 10000 tokens \(3\.3% of the run\), 90(\.0)?s$", capsys.readouterr().out, re.M)


def test_a_run_without_the_step_records_that_it_did_not_run(world, store, monkeypatch, capsys):  # AC-261.12
    bench_world(world, monkeypatch, docs=False)
    assert runs.main(["benchmark", "build"]) == 0
    (r,) = benchmark_records(store)
    assert r["benchmark"].get("docs_step") == {"ran": False}
    assert "  docs step: did not run" in capsys.readouterr().out.splitlines()


# ---------------- AC-261.13: the journey record and the kill check ----------------

WINDOW = (20, 25)                      # minutes after 08:00: the child's build:docs phase


class Issues:
    def __init__(self):
        self.created: list[tuple[str, str, list[str]]] = []

    def __call__(self, title, body, labels):
        self.created.append((title, body, labels))
        return "https://github.com/ika100/sdlc-foundry/issues/1"


@pytest.fixture()
def issues(monkeypatch):
    seen = Issues()
    monkeypatch.setattr(feedback, "create_issue", seen)
    return seen


def measure(world, capsys, *extra, docs_tokens=10_000, with_step=True):  # noqa: F811
    """A system ship whose child works at minutes 15, 22 (inside the docs phase) and 40; the coordinator reads 300 in all."""
    child = Transcript().model(15, u(30_000), "m_r1").model(22, u(docs_tokens), "m_r2").model(40, u(30_000), "m_r3")
    world.child("child1", child)
    system_ship(world, phases=[("build:docs", *WINDOW)] if with_step else [])
    j = journey("jr1", stages={"2.build": times(60)})
    world.add_records(j)
    code, out, _ = world.measure(capsys, world.coordinator(coordinator()), "--journey", "jr1", *extra)
    assert code == 0
    return out


def step_of(out):
    assert "docs_step" in out, sorted(out)
    return out["docs_step"]


def test_the_kill_threshold_is_five_percent():  # AC-261.13
    assert journey_measure.DOCS_KILL_SHARE == 0.05


def test_the_record_states_tokens_share_time_and_verdict(journey_world, capsys, issues):  # AC-261.13
    step = step_of(measure(journey_world, capsys, "--docs-correct", "yes", docs_tokens=2_000))
    total = 30_000 + 2_000 + 30_000 + 300
    assert step["ran"] is True and step["tokens"] == 2_000 and step["duration_s"] == 300.0
    assert step["share"] == pytest.approx(2_000 / total, abs=0.001)
    assert step["correct"] is True and step["verdict"] == "keep" and not issues.created


def test_a_share_over_the_threshold_without_correct_docs_removes_the_step_and_opens_one_issue(journey_world, capsys, issues):  # AC-261.13
    out = measure(journey_world, capsys, "--docs-correct", "no")
    step = step_of(out)
    assert step["share"] > 0.05 and step["correct"] is False and step["verdict"] == "remove"
    ((title, _body, _labels),) = issues.created
    assert re.fullmatch(r"Remove the docs step: journey jr1 spent [\d.]+% of its tokens on it", title)


def test_a_share_over_the_threshold_with_correct_docs_keeps_the_step(journey_world, capsys, issues):  # AC-261.13
    step = step_of(measure(journey_world, capsys, "--docs-correct", "yes"))
    assert step["share"] > 0.05 and step["verdict"] == "keep" and not issues.created


def test_a_share_over_the_threshold_nobody_judged_is_unjudged_and_opens_no_issue(journey_world, capsys, issues):  # AC-261.13
    step = step_of(measure(journey_world, capsys))
    assert step["correct"] is None and step["verdict"] == "unjudged" and not issues.created


def test_a_share_under_the_threshold_is_kept_whatever_the_verdict_on_the_docs(journey_world, capsys, issues):  # AC-261.13
    step = step_of(measure(journey_world, capsys, "--docs-correct", "no", docs_tokens=500))
    assert step["share"] <= 0.05 and step["verdict"] == "keep" and not issues.created


def test_a_journey_without_the_step_says_it_did_not_run(journey_world, capsys, issues):  # AC-261.13
    step = step_of(measure(journey_world, capsys, with_step=False))
    assert step["ran"] is False and step["verdict"] == "keep" and not issues.created


def test_an_open_issue_with_the_same_title_is_not_filed_twice(journey_world, capsys, issues, tmp_path):  # AC-261.13
    measure(journey_world, capsys, "--docs-correct", "no")
    ((title, _, _),) = issues.created
    gh = journey_world.root / "bin" / "gh"
    answers = tmp_path / "issues.json"
    answers.write_text(json.dumps([{"title": title, "number": 1}]))
    gh.write_text(gh.read_text().replace('else echo "[]"', f'elif [ "$1 $2" = "issue list" ]; then cat "{answers}"; else echo "[]"'))
    journey_world.records = []
    measure(journey_world, capsys, "--docs-correct", "no")
    assert len(issues.created) == 1


def test_the_journey_record_gets_the_step_as_a_follow_up(journey_world, capsys, issues, store, clock):  # AC-261.13
    measure(journey_world, capsys, "--docs-correct", "no")
    lines = [json.loads(text) for name, text in store.files.items() if ".docs_step." in name]   # the store is attached: the flush wrote it
    lines = [ln for ln in lines + buffered_lines() if ln.get("followup") == "docs_step" and ln["run_id"] == "jr1"]
    assert len(lines) == 1 and '"remove"' in json.dumps(lines[0])


def test_the_step_counts_only_the_sessions_of_the_repo_that_ran_it(journey_world, capsys, issues):  # AC-261.13 (#1786)
    """A second repo working in the same minutes (the system ship) is not the docs step; the cost is recorded with the tokens."""
    journey_world.child("child1", Transcript().model(22, u(2_000), "m_r2"))
    journey_world.child("child2", Transcript().model(22, u(50_000), "m_other"))
    system_ship(journey_world, phases=[("build:docs", *WINDOW)])
    journey_world.add_records(run_record("r2", "ship", 5, 55, repo="ika100-demo/shop-web", sessions=["child2"], parent="ps1"))
    code, out, _ = journey_world.measure(capsys, journey_world.coordinator(coordinator()))
    assert code == 0
    assert out["docs_step"]["tokens"] == 2_000 and "cost_usd" in out["docs_step"]


def test_the_text_output_has_a_docs_step_line(journey_world, capsys, issues):  # AC-261.13
    child = Transcript().model(22, u(10_000), "m_r2")
    journey_world.child("child1", child)
    system_ship(journey_world, phases=[("build:docs", *WINDOW)])
    code, text, _ = journey_world.measure_text(capsys, journey_world.coordinator(coordinator()))
    assert code == 0 and any(ln.strip().startswith("docs step:") for ln in text.splitlines())
