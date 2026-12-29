"""Unit tests of onesession_state (spec 292, t1): refusals, git marker, rounds, tree key, state file, PR body."""
import onesession_state as st
from support_292 import SID, build_commit, commit, git, make_repo, mark
import spec


def sp_of(repo):
    return spec.find(repo, SID)


def test_constants():
    assert st.SHAPES == ("service-python", "library-python", "platform")
    assert (st.MAX_CRITERIA, st.ROUND_CAP, st.FAULT_BUDGET, st.FAULT_MAX) == (12, 3, 1800, 20)
    assert st.MARKER == "Build-path: one-session" and st.STATE_FILE == "cplat-one-session.json"


def test_refusal_order_and_clean_spec(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    assert st.refusal(repo, sp_of(repo)) is None


def test_refusal_reasons(tmp_path, monkeypatch):
    for sub, kw, text in [("a", {"status": "draft"}, f"{SID} is draft; only an approved spec is built"),
                          ("b", {"shape": "service-go"}, "shape service-go has no fault check"),
                          ("c", {"extra": "parent: 100-x\n"}, f"{SID} is a part of system spec 100-x"),
                          ("d", {"n": 13}, f"{SID} has 13 active criteria (at most 12)"),
                          ("e", {"plan": True}, "today's path has started: plan.md exists")]:
        d = tmp_path / sub
        d.mkdir()
        repo = make_repo(d, monkeypatch, **kw)
        assert text in (st.refusal(repo, sp_of(repo)) or ""), sub


def test_refusal_acceptance_commit_and_marked_branch_skips_refusals(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    git(repo, "checkout", "-q", "-b", f"feature/{SID}")
    sha = commit(repo, f"test(007): acceptance tests for {SID}", {"tests/test_x.py": "x = 1\n"})
    assert st.refusal(repo, sp_of(repo)) == f"today's path has started: acceptance tests committed in {sha[:7]}"


def test_marked_spec_skips_all_but_status(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch, n=13)
    mark(repo)
    assert st.refusal(repo, sp_of(repo)) is None
    assert st.is_one_session(repo, SID) and st.path_of(repo, SID) == "one-session"
    git(repo, "checkout", "-q", "main")
    assert st.is_one_session(repo, SID)                # found on feature/<id>
    assert st.path_of(repo, None) == "role-agents"


def test_path_of_unmarked(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    assert not st.is_one_session(repo, SID) and st.path_of(repo, SID) == "role-agents"


def test_rounds_from_trailers_then_state(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    mark(repo, rounds=2)
    assert st.rounds(repo, SID) == 2
    assert st.add_round(repo, SID, "red check") is True
    assert st.rounds(repo, SID) == 3
    assert st.add_round(repo, SID, "red check") is False
    assert st.rounds(repo, SID) == 3


def test_state_roundtrip_atomic_and_spec_scoped(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    assert st.load(repo, SID) == {}
    st.save(repo, SID, {"rounds": 1})
    assert st.load(repo, SID)["rounds"] == 1
    assert st.load(repo, "008-other") == {}
    assert str(st.state_path(repo).parent) == git(repo, "rev-parse", "--absolute-git-dir")
    assert st.state_path(repo).name == st.STATE_FILE
    assert not list(st.state_path(repo).parent.glob(".cplat-one-session*.tmp"))


def test_check_cache_is_per_commit_and_pruned(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    st.put_check(repo, SID, "aaa", "lint", {"result": "green"})
    assert st.cached_check(repo, SID, "aaa", "lint") == {"result": "green"}
    assert st.cached_check(repo, SID, "bbb", "lint") is None
    assert st.cached_check(repo, SID, "aaa", "test") is None
    for i in range(st.KEEP_COMMITS + 2):
        st.put_check(repo, SID, f"c{i}", "lint", {"result": "red"})
    assert len(st.load(repo, SID)["commits"]) == st.KEEP_COMMITS


def test_tree_key_ignores_docs_not_code(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    k = st.tree_key(repo)
    commit(repo, "docs: note", {"docs/n.md": "x\n", "README.md": "y\n"})
    assert st.tree_key(repo) == k
    commit(repo, "feat: code", {"src/b.py": "x = 1\n"})
    assert st.tree_key(repo) != k
    assert st.tree_key(repo, "HEAD~1") == k


def test_review_current_follows_the_tree(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    mark(repo)
    assert not st.review_current(repo, SID)
    sha = build_commit(repo)
    st.record_outcome(repo, SID, sha, "passed")
    assert st.review_current(repo, SID)
    commit(repo, "docs: note", {"docs/n.md": "x\n"})
    assert st.review_current(repo, SID)
    build_commit(repo, 2)
    assert not st.review_current(repo, SID)
    st.record_outcome(repo, SID, git(repo, "rev-parse", "HEAD"), "red")
    assert not st.review_current(repo, SID)


def test_unfinished_line(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch, n=3)
    mark(repo)
    build_commit(repo)                                          # all three tested
    assert st.unfinished_line(repo, SID) == "not finished in one session: 0 of 3 criteria done, missing: AC-007.1, AC-007.2, AC-007.3"
    assert st.unfinished_line(repo, SID, ["AC-007.2"]) == "not finished in one session: 2 of 3 criteria done, missing: AC-007.2"
    st.record_outcome(repo, SID, git(repo, "rev-parse", "HEAD"), "passed", met=["AC-007.1", "AC-007.2", "AC-007.3"])
    assert st.unfinished_line(repo, SID) is None


def test_is_one_session_record():
    assert st.is_one_session_record({"build_path": "one-session"})
    assert st.is_one_session_record({"benchmark": {"build_path": "one-session"}})
    assert not st.is_one_session_record({"build_path": "role-agents", "benchmark": None})


def test_pr_body_without_old_line_appends_the_new_one():
    out = st.pr_body("# T\n\ntext\n", 1, "fault check skipped: no changed source line")
    assert "**Build path:** one-session, rounds 1 of 3 · fault check skipped: no changed source line" in out
    assert st.CHECKLIST_NEW in out
    assert out.index("**Build path:**") < out.index("text")
