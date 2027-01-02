"""Spec 287 acceptance tests: the retro section `Failure causes` (AC-287.6), the public issue (AC-287.7) and proposals (AC-287.8).

Seams (design.md): `retro_causes.section(records, followups, week)` / `render(sec, public)`, the report of `cplat platform retro`
(`failure_causes`), the posted issue body, `retro_report.leaks` and `retro_proposals.validate`. The reviews are `review` follow-up
lines in the fake run store, as `runs_review` writes them. The covered week is 2026-W43, the week before 2026-W42."""
import json

import pytest

import retro_report
import runs_store
from retro_world import SHOP, WEBUI, WEEK, Lazy, build, records, run, tracker  # noqa: F401  (tracker: fixture of `world`)
from review_world import CLASSES
from test_retro_cli import cli, issue_body, prepared, spec_p, world  # noqa: F401  (fixture)
from test_retro_proposals import check
from test_runs import clock, mem, store  # noqa: F401  (fixtures of `world`)

causes = Lazy("retro_causes")
retro_proposals = Lazy("retro_proposals")

FINDING = "the hidden tests failed because the loop never updated the todo count"
FINDING_2 = "the coder stopped after the first red test and never reran the suite"


def fail(name, ended, outcome="failed"):
    return run(name, ended, kind="benchmark", outcome=outcome, repo=SHOP)


def review(record, status="reviewed", klass=None, finding=None, evidence=None, reason=None, at=None, session="sess-1", step="build"):
    reviewed = status == "reviewed"
    return {"schema": 1, "followup": "review", "signature": "review", "run_id": record["run_id"],
            "at": at or record["ended_at"][:11] + "23:00:00Z", "run_ended_at": record["ended_at"], "run_kind": record["kind"],
            "rule": "benchmark", "status": status, "model": "haiku" if reviewed else None, "class": klass if reviewed else None,
            "evidence": (evidence or f"{session} {step}") if reviewed else None, "finding": (finding or FINDING) if reviewed else None,
            "reason": reason, "usage": None}


# covered week: three wrong-result, one agent-behaviour, one unreviewable, one never reviewed, one stopped by the weekly limit
W1, W2, W3 = (fail("w1", "2026-10-20T09:00:00Z"), fail("w2", "2026-10-21T09:00:00Z"), fail("w3", "2026-10-22T09:00:00Z"))
A1, U1 = fail("a1", "2026-10-23T09:00:00Z", "escalated"), fail("u1", "2026-10-24T09:00:00Z")
N1, L1 = fail("n1", "2026-10-24T10:00:00Z"), fail("l1", "2026-10-24T11:00:00Z")
# the week before: one wrong-result, one environment
P1, P2 = fail("p1", "2026-10-13T09:00:00Z"), fail("p2", "2026-10-14T09:00:00Z")
RUNS = [W1, W2, W3, A1, U1, N1, L1, P1, P2]
REVIEWS = [review(W1, klass="wrong-result", session="sess-w1", finding=FINDING),
           review(W2, klass="wrong-result", session="sess-w2", finding=FINDING_2),
           review(W3, klass="wrong-result", session="sess-w3", finding="a third finding about the grader"),
           review(A1, klass="agent-behaviour", session="sess-a1", finding="the agent looped on the same edit"),
           review(U1, status="unreviewable", reason="transcript not found"),
           review(L1, status="pending", reason="weekly limit"),
           review(P1, klass="wrong-result", session="sess-p1", finding="an earlier wrong result"),
           review(P2, klass="environment", session="sess-p2", finding="the registry was down")]


def ids(*records_):
    return [r["run_id"] for r in records_]


def fill_world(world):
    for item in [*RUNS, *REVIEWS]:
        world.store.files[runs_store.record_path(item)] = json.dumps(item) + "\n"


def report_with_reviews():
    return build(records() + RUNS, followups=REVIEWS)


def count_of(report, klass):
    return report.get("failure_causes", {}).get("classes", {}).get(klass, {}).get("current")


# ---------------- AC-287.6: the section ----------------

def test_the_section_counts_the_causes_of_both_weeks_and_the_difference_ac_287_6():  # AC-287.6
    sec = causes.section(records() + RUNS, REVIEWS, WEEK)
    assert list(sec["classes"]) == CLASSES
    assert sec["classes"]["wrong-result"] == {"current": 3, "previous": 1, "diff": 2}
    assert sec["classes"]["agent-behaviour"] == {"current": 1, "previous": 0, "diff": 1}
    assert sec["classes"]["environment"] == {"current": 0, "previous": 1, "diff": -1}
    assert sec["classes"]["unknown"] == {"current": 0, "previous": 0, "diff": 0}
    assert sec["reviewed"] == {"current": 4, "previous": 2}
    assert sec["unreviewable"] == {"current": 1, "previous": 0}
    assert sec["not_reviewed"] == {"current": 2, "previous": 0}              # never reviewed, and stopped by the weekly limit
    assert sec["not_reviewed_weekly_limit"] == {"current": 1, "previous": 0}
    assert sec["no_data"] is False


def test_the_private_lists_name_each_run_with_evidence_and_finding_ac_287_6():  # AC-287.6
    sec = causes.section(records() + RUNS, REVIEWS, WEEK)
    assert sorted(sec["run_ids"]["wrong-result"]) == sorted(ids(W1, W2, W3)) and sec["run_ids"]["agent-behaviour"] == ids(A1)
    by_run = {e["run_id"]: e for e in sec["runs"]["wrong-result"]}
    assert by_run[W1["run_id"]] == {"run_id": W1["run_id"], "evidence": "sess-w1 build", "finding": FINDING}
    assert P1["run_id"] not in by_run                                          # the covered week only


def test_the_newest_review_of_a_run_counts_ac_287_6():  # AC-287.6
    old = review(W1, klass="environment", at="2026-10-20T10:00:00Z", finding="an older opinion")
    new = review(W1, klass="spec-gap", at="2026-10-22T10:00:00Z", finding="a newer opinion")
    sec = causes.section([*records(), W1], [new, old], WEEK)
    assert sec["classes"]["spec-gap"]["current"] == 1 and sec["classes"]["environment"]["current"] == 0


def test_a_week_without_reviews_says_no_data_for_this_week_ac_287_6():  # AC-287.6
    sec = causes.section(records() + [N1], [], WEEK)
    assert sec["no_data"] is True and sec["reviewed"] == {"current": 0, "previous": 0}
    assert sec["not_reviewed"] == {"current": 1, "previous": 0}
    lines = causes.render(sec, True).strip().splitlines()
    assert lines[0] == "## Failure causes" and lines[1] == "no data for this week"


def test_the_rendered_section_has_the_table_the_counters_and_the_runs_per_cause_ac_287_6():  # AC-287.6
    sec = causes.section(records() + RUNS, REVIEWS, WEEK)
    lines = causes.render(sec, False).strip().splitlines()
    assert lines[0] == "## Failure causes"
    table = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines if ln.startswith("|")]
    assert table[0] == ["cause", "runs", "prev", "diff"]
    rows = {r[0]: r[1:] for r in table[1:] if r[0] in CLASSES}
    assert list(rows) == CLASSES
    assert rows["wrong-result"] == ["3", "1", "+2"] and rows["environment"] == ["0", "1", "-1"] and rows["unknown"] == ["0", "0", "0"]
    assert "unreviewable 1 (prev 0) · not reviewed 2 (prev 0), weekly limit 1 (prev 0)" in lines
    (per_cause,) = [ln for ln in lines if ln.startswith("runs per cause: ")]
    groups = {g.split(": ")[0]: sorted(g.split(": ")[1].split(", ")) for g in per_cause[len("runs per cause: "):].split("; ")}
    assert groups == {"wrong-result": sorted(ids(W1, W2, W3)), "agent-behaviour": ids(A1)}


def test_the_private_section_lists_each_run_with_its_evidence_and_finding_ac_287_6():  # AC-287.6
    sec = causes.section(records() + RUNS, REVIEWS, WEEK)
    private = causes.render(sec, False).splitlines()
    assert f"- wrong-result {W1['run_id']} sess-w1 build — {FINDING}" in private
    assert f"- agent-behaviour {A1['run_id']} sess-a1 build — the agent looped on the same edit" in private


def test_the_retro_report_has_the_section_after_the_escalations_ac_287_6(world, capsys):  # AC-287.6
    fill_world(world)
    assert cli("--json") == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc.get("failure_causes", {}).get("classes", {}).get("wrong-result") == {"current": 3, "previous": 1, "diff": 2}
    assert cli() == 0
    out = capsys.readouterr().out
    assert "## Failure causes" in out and out.index("## Escalations") < out.index("## Failure causes")
    assert f"- wrong-result {W1['run_id']} sess-w1 build — {FINDING}" in out           # the private report lists the findings


def test_the_retro_of_a_week_without_reviews_prints_no_data_ac_287_6(world, capsys):  # AC-287.6
    assert cli() == 0
    out = capsys.readouterr().out
    assert "## Failure causes" in out and "no data for this week" in out


# ---------------- AC-287.7: the public issue ----------------

def test_the_public_issue_holds_counts_and_run_ids_only_ac_287_7(world, tmp_path):  # AC-287.7
    fill_world(world)
    d = prepared(world, tmp_path, {"specs": [], "prompts": []})
    assert cli("post", "--dir", str(d)) == 0
    body = issue_body(world)
    assert "## Failure causes" in body
    section = body[body.index("## Failure causes"):]
    rows = {c[0]: c[1:] for c in ([x.strip() for x in ln.strip().strip("|").split("|")] for ln in section.splitlines() if ln.startswith("|"))}
    assert rows["wrong-result"] == ["3", "1", "+2"]
    for run_id in ids(W1, W2, W3, A1):
        assert run_id in section
    for private in (FINDING, FINDING_2, "the agent looped", "sess-w1", "sess-a1", "sess-w2", "build —", "transcript not found"):
        assert private not in body, private
    for absent in ids(P1, P2, N1, L1, U1):                                                  # previous week, and runs without a review
        assert absent not in section, absent
    for name in (SHOP, WEBUI, "shop-api", "merge failed"):                                  # AC-090.11 still holds
        assert name.lower() not in body.lower(), name


def test_the_private_report_in_the_store_keeps_the_findings_ac_287_7(world, tmp_path):  # AC-287.7
    fill_world(world)
    d = prepared(world, tmp_path, {"specs": [], "prompts": []})
    assert cli("post", "--dir", str(d)) == 0
    md = world.store.files[f"retros/{WEEK}.md"]
    assert f"- wrong-result {W1['run_id']} sess-w1 build — {FINDING}" in md


def test_a_finding_an_evidence_pointer_or_a_session_id_in_public_text_is_a_leak_ac_287_7():  # AC-287.7
    report = report_with_reviews()
    assert retro_report.leaks("Merges are fine.", report) == []
    assert f"finding of run {W1['run_id']}" in retro_report.leaks(f"We saw that {FINDING}.", report)
    assert f"evidence of run {W1['run_id']}" in retro_report.leaks("look at sess-w1 build", report)
    assert "session sess-a1" in retro_report.leaks("it happened in sess-a1 somewhere", report)


def test_the_public_render_has_no_finding_evidence_or_session_ac_287_7():  # AC-287.7
    sec = causes.section(records() + RUNS, REVIEWS, WEEK)
    public = causes.render(sec, True)
    assert "## Failure causes" in public and W1["run_id"] in public
    for private in (FINDING, "sess-w1", "sess-a1", "looped", "transcript not found"):
        assert private not in public


# ---------------- AC-287.8: proposals ----------------

def cause_p(klass="wrong-result", n=3, title="Tell the grader what the count means", **over):
    over.setdefault("problem", "Three benchmark runs ended with a wrong result. It costs reruns.")
    return spec_p(title, evidence=[{"ref": f"failure_causes.{klass}", "value": n}], **over)


def test_a_class_with_3_reviewed_runs_supports_a_spec_proposal_and_shows_as_class_n_runs_ac_287_8():  # AC-287.8
    r = report_with_reviews()
    c = check(r, [cause_p()])
    assert c.refused == [] and [p["title"] for p in c.specs] == ["Tell the grader what the count means"]
    public = retro_proposals.render_public_section(c)
    assert "wrong-result: 3 runs" in public and FINDING not in public


@pytest.mark.parametrize("klass, n", [("agent-behaviour", 1), ("environment", 0)])
def test_a_class_with_fewer_than_3_runs_gives_no_evidence_ac_287_8(klass, n):  # AC-287.8
    r = report_with_reviews()
    assert count_of(r, klass) == n                                           # the report counts the class, and the count is too small
    c = check(r, [cause_p(klass, n)])
    assert c.specs == [] and c.refused == ['refused spec proposal 1 "Tell the grader what the count means": no evidence from this report']


def test_a_class_with_2_runs_gives_no_evidence_ac_287_8():  # AC-287.8
    two = [review(W1, klass="wrong-result", session="sess-w1"), review(W2, klass="wrong-result", session="sess-w2", finding=FINDING_2)]
    r = build(records() + [W1, W2], followups=two)
    assert count_of(r, "wrong-result") == 2
    c = check(r, [cause_p("wrong-result", 2)])
    assert c.specs == [] and c.refused == ['refused spec proposal 1 "Tell the grader what the count means": no evidence from this report']


def test_the_unknown_class_never_supports_a_proposal_ac_287_8():  # AC-287.8
    unknown = [fail(f"k{i}", f"2026-10-2{i}T09:00:00Z") for i in range(3)]
    fus = [review(r, klass="unknown", finding=f"no idea {i}") for i, r in enumerate(unknown)]
    r = build(records() + unknown, followups=fus)
    assert count_of(r, "unknown") == 3
    c = check(r, [cause_p("unknown", 3)])
    assert c.specs == [] and len(c.refused) == 1 and "no evidence from this report" in c.refused[0]


def test_a_proposal_that_quotes_a_finding_is_refused_and_uses_no_slot_ac_287_8():  # AC-287.8
    r = report_with_reviews()
    quoting = cause_p(title="Quote", problem=f"We saw that {FINDING} in the week. It costs reruns.")   # 30+ characters of a finding
    fine = [spec_p(f"Good {i}") for i in range(5)]
    c = check(r, [quoting, *fine])
    assert c.refused == ['refused spec proposal 1 "Quote": quotes a review finding']
    assert [p["title"] for p in c.specs] == [f"Good {i}" for i in range(5)]


def test_a_finding_is_also_found_in_title_and_spec_line_after_lowercasing_and_spacing_ac_287_8():  # AC-287.8
    r = report_with_reviews()
    shouted = FINDING_2.upper().replace(" ", "  ")
    c = check(r, [cause_p(title="Two", spec_line=f"Fix: {shouted}")])
    assert c.specs == [] and c.refused == ['refused spec proposal 1 "Two": quotes a review finding']


def test_a_failure_cause_proposal_counts_toward_the_limit_of_5_ac_287_8():  # AC-287.8
    r = report_with_reviews()
    c = check(r, [cause_p(), *[spec_p(f"Other {i}") for i in range(5)]])
    assert len(c.specs) == 5 and [p["title"] for p in c.specs][0] == "Tell the grader what the count means"
    assert len(c.refused) == 1 and c.refused[0].startswith('refused spec proposal 6 "Other 4"')


def test_the_evidence_index_names_only_classes_with_at_least_3_runs_ac_287_8():  # AC-287.8
    r = report_with_reviews()
    assert r["evidence"].get("failure_causes.wrong-result") == 3
    assert "failure_causes.agent-behaviour" not in r["evidence"] and "failure_causes.unknown" not in r["evidence"]
    before = retro_report.previous_index(r)
    assert before.get("failure_causes.wrong-result") == 1 and before.get("failure_causes.agent-behaviour") == 0
