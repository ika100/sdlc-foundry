"""Spec 294 acceptance tests: the driver, the lines of the fault check and the survivors the reviewer gets (AC-294.1, AC-294.3, AC-294.4).

Same world as spec 292 (support_292): `drive` runs in this process for one commit, then `wait` reports it; `devbox` and `claude` are
scripts on PATH and `mutation.mutate_copy` is a recorder that answers with a result of the fault check in the shape of design.md
"faultcheck.run". No check, fault run or reviewer is ever real. AC-294.6 (the repeated comparison) has no automated test: it is a
done-condition made by a person after the build.
"""
import re

import onesession_review
import pr_summary
import ship_report
from support_292 import SID, World, build_commit, git, make_repo, mark, verification


def ready(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch, shape="library-python", n=2)
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    w.reply(w.good_reply(n=2))
    build_commit(repo)
    return repo, w


def first(out):
    return out.splitlines()[0]


def fault_rec(file, line, what, source, **kw):
    return {"key": f"{abs(hash((file, line, what))) % 16 ** 16:016x}", "file": file, "line": line, "what": what, "source": source,
            "result": "survivor", "by": None, "carried": False, "not_tried_again": False, **kw}


def assert_line_in_pr_summary_and_report(repo, line):
    """The top of the PR summary names the path and rounds and puts the line first among the risks; the ship report says it too."""
    block = pr_summary.render(repo, body="## Summary\n", title="feat(app): is_adult", spec=SID, base="main")
    review = next(ln for ln in block.splitlines() if ln.startswith("- **Review:**"))
    risks = next(ln for ln in block.splitlines() if ln.startswith("- **Risks and follow-ups:**"))
    assert "one-session build, rounds 0 of 3" in review
    assert risks.removeprefix("- **Risks and follow-ups:** ").startswith(line)
    st = {"spec": SID, "pr": "https://github.com/acme/work/pull/1", "merge": False, "build_path": "one-session", "fix_rounds": 0}
    report = "\n".join(ship_report.lines(ship_report.data(repo, st)))
    assert f"path: one-session, rounds 0 of 3, {line}" in report and "plan:" not in report


# ---------------- AC-294.1: no maximum, the lines in every place ----------------

def test_the_driver_sets_no_maximum_and_30_minutes_and_the_whole_suite_ac_294_1(tmp_path, monkeypatch, capsys):  # AC-294.1
    repo, w = ready(tmp_path, monkeypatch)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.fault_calls
    assert call["limit"] is None and call["budget"] == 1800 and call["all_tests"] is True and call["prior"] is None


def test_a_complete_check_says_n_of_m_tried_and_c_caught_everywhere_ac_294_1(tmp_path, monkeypatch, capsys):  # AC-294.1
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = w.fault(selected=2, tried=2, caught=1, survivors=["src/app.py:2 18 → 19"])
    w.reply(w.good_reply(survivors=["F1"]))
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    line = "fault check: 2 of 2 faults tried, 1 caught"
    assert line in out and line in verification(repo)
    assert_line_in_pr_summary_and_report(repo, line)


def test_an_incomplete_check_is_stated_and_does_not_stop_the_build_ac_294_1(tmp_path, monkeypatch, capsys):  # AC-294.1
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = w.fault(selected=150, tried=61, caught=55, faults=[])
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    line = "fault check incomplete: 61 of 150 faults tried, 55 caught"
    assert line in out and line in verification(repo)
    assert_line_in_pr_summary_and_report(repo, line)


def test_a_red_baseline_says_zero_tried_and_does_not_stop_the_build_ac_294_1(tmp_path, monkeypatch, capsys):  # AC-294.1
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = {"spec": SID, "status": "error", "reason": "the fast test suite fails before any fault", "selected": 3,
                      "tried": 0, "caught": 0, "carried": 0, "survivors": [], "faults": []}
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    line = "fault check incomplete: 0 of 3 faults tried, 0 caught"
    assert line in out and line in verification(repo)
    assert_line_in_pr_summary_and_report(repo, line)


def test_a_skipped_check_is_stated_the_same_way_ac_294_1(tmp_path, monkeypatch, capsys):  # AC-294.1
    repo, w = ready(tmp_path, monkeypatch)
    w.fault_result = {"spec": SID, "status": "skipped", "reason": "no changed source line to mutate"}
    rc, out, err = w.drive(capsys)
    assert rc == 0 and first(out).startswith("PASSED: "), out + err
    (call,) = w.fault_calls
    assert call["limit"] is None and "prior" in call and call["prior"] is None      # the skipped round went through the new path
    assert "fault check skipped: no changed source line" in out
    assert "fault check skipped: no changed source line" in verification(repo)
    assert_line_in_pr_summary_and_report(repo, "fault check skipped: no changed source line")


# ---------------- AC-294.3: the earlier round goes to the next one ----------------

def test_a_later_round_gets_the_faults_of_the_earlier_one_and_says_what_it_took_over_ac_294_3(tmp_path, monkeypatch, capsys):  # AC-294.3
    repo, w = ready(tmp_path, monkeypatch)
    earlier = [fault_rec("src/app.py", 2, "18 → 19", "return age >= 18"),
               fault_rec("src/app.py", 2, "return value → None", "return age >= 18", result="caught", by="tests/test_app.py")]
    w.fault_result = w.fault(selected=2, tried=2, caught=1, survivors=["src/app.py:2 18 → 19"], faults=earlier)
    doc = w.good_reply(survivors=["F1"])
    doc["criteria"] = doc["criteria"][:1]                               # a refused review: round 2 follows
    w.reply(doc)
    sha1 = git(repo, "rev-parse", "HEAD")
    rc, out, err = w.drive(capsys, sha1)
    assert rc == 1 and first(out) == "FINDINGS: round 1 of 3", out + err

    build_commit(repo, 2)
    w.fault_result = w.fault(selected=2, tried=2, caught=2, carried=1, faults=[])
    w.reply(w.good_reply())
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    one, two = w.fault_calls
    assert one.get("prior") is None
    assert two.get("prior") == {"commit": sha1, "faults": earlier}
    assert two["limit"] is None and two["budget"] == 1800
    line = "fault check: 2 of 2 faults tried, 2 caught (1 from an earlier round)"
    assert line in out and line in verification(repo)
    assert w.status(capsys)["last"]["fault"]["carried"] == 1


# ---------------- AC-294.4: every survivor goes to the reviewer ----------------

def survivors_world(tmp_path, monkeypatch, *, lines_b=20):
    """42 survivors (more than any earlier maximum), two on each line of src/b.py and one each on two lines of src/a.py; the
    result lists the lines of src/b.py first and from the last line to the first."""
    repo, w = ready(tmp_path, monkeypatch)
    faults: list[dict] = []
    for ln in range(lines_b, 0, -1):
        faults += [fault_rec("src/b.py", ln, "Lt → GtE", f"if a < {ln}:"), fault_rec("src/b.py", ln, "return value → None", f"if a < {ln}:")]
    faults += [fault_rec("src/a.py", 9, "True → False", "return True"), fault_rec("src/a.py", 5, "3 → 4", "x = 3")]
    expect = sorted(faults, key=lambda f: (f["file"], f["line"]))        # stable: the order within a line is kept
    w.fault_result = w.fault(selected=len(faults), tried=len(faults), caught=0, faults=faults,
                             survivors=[f"{f['file']}:{f['line']} {f['what']}" for f in faults])
    w.reply(w.good_reply(survivors=[f"F{i}" for i in range(1, len(faults) + 1)]))
    return repo, w, expect


def expected_section(expect):
    out: list[str] = []
    for i, f in enumerate(expect, 1):
        if i == 1 or (expect[i - 2]["file"], expect[i - 2]["line"]) != (f["file"], f["line"]):
            out.append(f"{f['file']}:{f['line']}  {f['source']}")
        out.append(f"  F{i} {f['what']}")
    return out


def test_the_reviewer_gets_every_survivor_sorted_and_grouped_by_line_ac_294_4(tmp_path, monkeypatch, capsys):  # AC-294.4
    repo, w, expect = survivors_world(tmp_path, monkeypatch)
    assert len(expect) == 42
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.reviews()
    section = call["prompt"].split("## SURVIVORS", 1)[1].split("## CHANGES", 1)[0].strip().splitlines()
    assert section == expected_section(expect)


def test_the_reviewer_is_told_what_not_observable_means_ac_294_4(tmp_path, monkeypatch, capsys):  # AC-294.4
    repo, w, expect = survivors_world(tmp_path, monkeypatch, lines_b=1)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.reviews()
    prompt = call["prompt"]
    assert "`not observable` holds only when no input, output, stored data or error could show the fault" in prompt
    assert "A doubtful one is a `gap`" in prompt
    assert "Give each id its own verdict" in prompt


def test_verification_lists_all_survivors_in_the_same_order_with_verdict_and_reason_ac_294_4(tmp_path, monkeypatch, capsys):  # AC-294.4
    repo, w, expect = survivors_world(tmp_path, monkeypatch)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    rows = [ln for ln in verification(repo).split("## Fault check", 1)[1].split("## Checks", 1)[0].splitlines() if re.match(r"\| F\d+ ", ln)]
    assert rows == [f"| F{i} {f['file']}:{f['line']} {f['what']} | not observable | no output shows it |" for i, f in enumerate(expect, 1)]


def test_an_earlier_survivor_not_tried_again_is_marked_for_the_reviewer_ac_294_4(tmp_path, monkeypatch, capsys):  # AC-294.4
    repo, w = ready(tmp_path, monkeypatch)
    faults = [fault_rec("src/app.py", 2, "18 → 19", "return age >= 18", not_tried_again=True)]
    w.fault_result = w.fault(selected=3, tried=2, caught=2, carried=2, faults=faults, survivors=["src/app.py:2 18 → 19"])
    w.reply(w.good_reply(survivors=["F1"]))
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    (call,) = w.reviews()
    assert "  F1 18 → 19 (not tried again)" in call["prompt"].splitlines()
    assert "| F1 src/app.py:2 18 → 19 (not tried again) | not observable | no output shows it |" in verification(repo).splitlines()


def test_a_survivor_of_a_shared_line_without_its_own_verdict_is_a_finding_ac_294_4(tmp_path, monkeypatch, capsys):  # AC-294.4
    repo, w = ready(tmp_path, monkeypatch)
    faults = [fault_rec("src/app.py", 2, "Lt → GtE", "if a < b:"), fault_rec("src/app.py", 2, "return value → None", "if a < b:")]
    w.fault_result = w.fault(selected=2, tried=2, caught=0, faults=faults,
                             survivors=["src/app.py:2 Lt → GtE", "src/app.py:2 return value → None"])
    w.reply(w.good_reply(survivors=["F1"]))                              # one verdict for the group: F2 has none
    rc, out, err = w.drive(capsys)
    assert rc == 1 and first(out) == "FINDINGS: round 1 of 3", out + err
    assert "- F2: no verdict" in out.splitlines()
    (call,) = w.reviews()
    section = call["prompt"].split("## SURVIVORS", 1)[1].split("## CHANGES", 1)[0].strip().splitlines()
    assert section == ["src/app.py:2  if a < b:", "  F1 Lt → GtE", "  F2 return value → None"]   # two ids under one line


def test_survivor_rows_sort_by_file_and_line_and_number_them_ac_294_4():  # AC-294.4
    rows = onesession_review.survivor_rows([
        fault_rec("src/b.py", 3, "True → False", "return True"),
        fault_rec("src/a.py", 9, "Lt → GtE", "if a < b:"),
        fault_rec("src/a.py", 9, "return value → None", "if a < b:"),
        fault_rec("src/a.py", 2, "3 → 4", "x = 3")])
    assert [(r["id"], r["file"], r["line"], r["what"]) for r in rows] == [
        ("F1", "src/a.py", 2, "3 → 4"), ("F2", "src/a.py", 9, "Lt → GtE"), ("F3", "src/a.py", 9, "return value → None"),
        ("F4", "src/b.py", 3, "True → False")]
    assert rows[0]["source"] == "x = 3" and rows[0]["not_tried_again"] is False
