"""#1225: `cplat next` read the whole run store of a month (every record text, 31 days) on each call, 6 to 12 s on a healthy
network, close to its 20 s limit per source; and a source that timed out still gave items derived from the partial state
("1 release to promote"). The store keeps each day it read, keyed by the day's git tree id, and fetches only changed days;
the store status is asked once per `cplat next`; a failed source leaves the deploy step and the ship items out."""
from __future__ import annotations

import datetime as dt
import json
import threading

import pytest

import runlist
import runs
import runs_store
from support_192 import spec_text
from support_193 import BuildWorld

# ---------------- the run store cache ----------------


class FakeStore:
    """gh api graphql for a store whose day directories have a tree id each; records every query."""

    def __init__(self, days, *, oid_query_fails=False):
        self.oids = {d: f"tree-{d:%m%d}-1" for d in days}
        self.queries: list[list[str]] = []
        self.oid_query_fails = oid_query_fails
        self.lock = threading.Lock()

    def gh(self, args, *, input=None, timeout=10.0):
        query = next(a for a in args if a.startswith("query="))
        paths = [part.split('"')[0] for part in query.split("HEAD:")[1:]]
        with_text = "entries" in query
        with self.lock:
            self.queries.append(["text" if with_text else "oid", *paths])
        if not with_text and self.oid_query_fails:
            return 1, "", "HTTP 502: Bad Gateway"
        data = {}
        for n, p in enumerate(paths):
            day = dt.date(*map(int, p.split("/")[1:4]))
            oid = self.oids.get(day)
            if oid is None:
                data[f"d{n}"] = None
            elif with_text:
                data[f"d{n}"] = {"oid": oid, "entries": [{"name": "r.json", "object": {"text": f"{p} {oid}"}}]}
            else:
                data[f"d{n}"] = {"oid": oid}
        return 0, json.dumps({"data": {"repository": data}}), ""

    def fetched_days(self) -> list[str]:
        return sorted(p for q in self.queries if q[0] == "text" for p in q[1:])


def month(n=31):
    start = dt.date(2026, 11, 1)
    return [start + dt.timedelta(days=i) for i in range(n)]


@pytest.fixture
def fake(monkeypatch):
    f = FakeStore(month())
    monkeypatch.setattr(runs_store, "gh", f.gh)
    return f


def test_a_second_read_asks_only_the_tree_ids_and_returns_the_same_files(fake, tmp_path):
    first = runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    assert len(fake.fetched_days()) == 31
    fake.queries.clear()
    second = runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    assert second == first
    assert [q[0] for q in fake.queries] == ["oid"]                       # one small query, no record texts


def test_only_the_days_whose_tree_changed_are_fetched_again(fake, tmp_path):
    runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    today = month()[-1]
    fake.oids[today] = "tree-new"
    fake.queries.clear()
    out = runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    assert fake.fetched_days() == [f"runs/{today:%Y/%m/%d}"]
    assert out[-1] == (f"runs/{today:%Y/%m/%d}/r.json", f"runs/{today:%Y/%m/%d} tree-new")
    assert [text for _, text in out][:-1] == [f"runs/{d:%Y/%m/%d} tree-{d:%m%d}-1" for d in month()[:-1]]


def test_a_day_without_a_directory_is_not_fetched(monkeypatch, tmp_path):
    f = FakeStore(month()[:10])
    monkeypatch.setattr(runs_store, "gh", f.gh)
    out = runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    assert len(out) == 10 and len(f.fetched_days()) == 10


def test_a_failing_tree_id_query_falls_back_to_fetching_every_day(monkeypatch, tmp_path):
    f = FakeStore(month(), oid_query_fails=True)
    monkeypatch.setattr(runs_store, "gh", f.gh)
    out = runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    assert len(out) == 31 and len(f.fetched_days()) == 31


def test_a_broken_cache_file_is_fetched_again(fake, tmp_path):
    runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    for p in (tmp_path / "acme__runs").glob("*.json"):
        p.write_text("{not json")
    fake.queries.clear()
    out = runs_store.GitHubStore("acme/runs", cache_dir=tmp_path).read(month())
    assert len(out) == 31 and len(fake.fetched_days()) == 31


def test_the_store_cplat_opens_keeps_its_days_in_the_state_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path))
    store = runs.open_store("acme/runs")
    assert store.cache_dir == tmp_path / "store-cache"


# ---------------- the store status, once per `cplat next` ----------------

def test_inside_shared_reads_the_store_status_asks_github_once(monkeypatch):
    monkeypatch.setenv("CPLAT_RUNS_REPO", "acme/runs")
    asked = []

    class Store:
        def visibility(self, deadline=None):
            asked.append(1)
            return "private"
    monkeypatch.setattr(runs, "open_store", lambda slug: Store())
    with runlist.shared_reads():
        threads = [threading.Thread(target=runs.store_status) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert runs.store_status().state == "ok"
    assert len(asked) == 1
    runs.store_status()
    assert len(asked) == 2                                                # outside the block every call asks


# ---------------- a timed-out source derives no items ----------------

@pytest.fixture
def gate():
    event = threading.Event()
    yield event
    event.set()


@pytest.fixture
def short(monkeypatch):
    import nextstate
    monkeypatch.setattr(nextstate, "SOURCE_SECONDS", 1)
    monkeypatch.setattr(nextstate, "TOTAL_SECONDS", 3)
    return nextstate


def hang_runs(monkeypatch, gate):
    def slow(*a, **k):
        gate.wait(60)
        return {"runs": []}
    monkeypatch.setattr(runlist, "collect", slow)


def first_staging(tmp_path, monkeypatch):
    """A service repo linked to a system repo without a staging instance: its deploy step is the first promotion to staging."""
    import staging as staging_mod
    w = BuildWorld(tmp_path, monkeypatch, shape="service-python")
    w.queue()
    w.commit("a.txt", "a", "feat: create tasks (#4)")
    w.read_head()

    class Model:
        def staging_promotion(self, component):
            return "after-dev-smoke"

        def instance(self, name, env):
            return None

    class Comp:
        name = "shop-api"
    monkeypatch.setattr(staging_mod, "_find", lambda repo, apps, svc: ("o/gitops", "applications/shop", Comp(), Model(), "o/n"))
    return w


def test_the_first_staging_promotion_is_offered_when_every_source_answers(tmp_path, monkeypatch, short):
    w = first_staging(tmp_path, monkeypatch)
    assert any(i["kind"] == "promote" for i in short.collect(w.repo)["items"])


def test_a_timed_out_run_read_gives_no_promote_item(tmp_path, monkeypatch, short, gate):
    w = first_staging(tmp_path, monkeypatch)
    hang_runs(monkeypatch, gate)
    state = short.collect(w.repo)
    assert any(u["source"] == "runs" for u in state["unavailable"])
    assert all(i["kind"] != "promote" for i in state["items"])


def approved_spec(tmp_path, monkeypatch):
    w = BuildWorld(tmp_path, monkeypatch, shape="service-python")
    w.queue()
    w._git("add", "-A")
    w._git(*w._git_id, "commit", "-qm", "chore: run policy")
    w.tag("v0.1.0")
    text = spec_text("001-tasks", "Create and list tasks").replace("status: draft", "status: approved") \
        .replace("shape: platform", "shape: service-python")
    w.commit("docs/specs/001-tasks/spec.md", text, "docs(spec): 001-tasks (#3)")
    w.read_head()
    return w


def test_a_timed_out_run_read_gives_no_ship_item(tmp_path, monkeypatch, short, gate):
    w = approved_spec(tmp_path, monkeypatch)
    assert any(i["kind"] == "ship" for i in short.collect(w.repo)["items"])
    hang_runs(monkeypatch, gate)
    state = short.collect(w.repo)
    assert any(u["source"] == "runs" for u in state["unavailable"])
    assert all(i["kind"] != "ship" for i in state["items"])


# ---------------- #1480: a flaky github read is asked once more ----------------

def follow_up_item():
    return {"id": "follow-up:o/web:0.1.0", "kind": "follow-up", "stage": "Release", "group": "stopped",
            "object": {"type": "pr", "repo": "o/web", "url": "https://github.com/o/web/pull/6"},
            "what": "release follow-up https://github.com/o/web/pull/6", "reason": "not merged: RED: docker (amd64)",
            "command": "cplat pr wait https://github.com/o/web/pull/6 --merge -R o/web", "cwd_repo": "o/web"}


@pytest.mark.parametrize("first", ["hangs", "fails"])
def test_a_github_read_that_does_not_answer_once_is_asked_again(tmp_path, monkeypatch, short, gate, first):
    """#1480: the red release follow-up is shown when the first follow-up read hangs or fails and the second answers."""
    import sysrelease_waiter
    w = first_staging(tmp_path, monkeypatch)
    calls = []

    def flaky(slug):
        calls.append(slug)
        if len(calls) == 1:
            if first == "fails":
                raise OSError("dial tcp: i/o timeout")
            gate.wait(60)
        return [follow_up_item()]
    monkeypatch.setattr(sysrelease_waiter, "next_items", flaky)
    state = short.collect(w.repo)
    assert len(calls) == 2
    assert any(i["kind"] == "follow-up" for i in state["items"])
    assert all("follow-up" not in u["kinds"] for u in state["unavailable"])


def test_a_github_read_that_fails_twice_is_named_unavailable(tmp_path, monkeypatch, short):
    """#1480: only one more try; a second failure lists the source as before."""
    import sysrelease_waiter
    w = first_staging(tmp_path, monkeypatch)
    calls = []

    def down(slug):
        calls.append(slug)
        raise OSError("dial tcp: i/o timeout")
    monkeypatch.setattr(sysrelease_waiter, "next_items", down)
    state = short.collect(w.repo)
    assert len(calls) == 2
    assert any("follow-up" in u["kinds"] for u in state["unavailable"])
