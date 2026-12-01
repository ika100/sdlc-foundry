"""#1196 (journey 32): one run-store timeout put a WARNING into the prod promotion PR body, with no retry and no refresh.

- A transient store read (timeout, dropped network) is tried again with the backoff of the other `gh` calls; any other error
  is not, and after the wait the evidence still says "could not be checked".
- The `--pr` run reuses the preview's successful read instead of reading the store again.
- `cplat instance promote --refresh-evidence <pr>` reads the records again and replaces the PR's Evidence section.
- A red staging smoke still gives a WARNING.

Seams: `evidence.open_store`, `evidence.sleep`, `evidence.now`, `promote.gh`, `gitops.open_pr` (fixtures of spec 093's tests)."""
import json

import pytest

import core
import evidence
import gitops
import promote
import runs
from test_gitops import SHA, gh, gitops_repo  # noqa: F401  (fixtures)
from test_staging_093_evidence import E, GREEN, EvGh, at_staging, dev_rec, ev, stg, summary  # noqa: F401  (fixtures)


class FlakyStore:
    """Fails with each of `errors` in turn, then answers with `records`; counts its reads."""

    def __init__(self, records, errors=()):
        self.records, self.errors, self.reads = records, list(errors), 0

    def read(self, days, deadline=None):
        self.reads += 1
        if self.errors:
            raise self.errors.pop(0)
        return [(p, json.dumps(r)) for p, r in self.records.items()]


@pytest.fixture()
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(core, "NETWORK_RETRY_MAX_WAIT", 5 * 60)     # the conftest sets it to 0
    monkeypatch.setattr(evidence, "sleep", slept.append)
    monkeypatch.setattr(runs, "_safe_buffer", lambda: [])
    return slept


def use(monkeypatch, store):
    monkeypatch.setattr(evidence, "open_store", lambda slug: store)
    return store


# ---------------- retry ----------------

def test_a_store_that_times_out_is_read_again_with_backoff_and_the_evidence_is_green(ev, waits, monkeypatch):
    store = use(monkeypatch, FlakyStore(GREEN, [RuntimeError("timeout"), RuntimeError("dial tcp 1.2.3.4:443: connect: network is down")]))
    s = summary()
    assert s.warning is None and s.staging["outcome"] == "passed"
    assert store.reads == 3 and waits == [10.0, 20.0]


def test_an_error_that_is_not_transient_is_not_read_again(ev, waits, monkeypatch):
    store = use(monkeypatch, FlakyStore(GREEN, [RuntimeError("HTTP 404: Not Found")]))
    s = summary()
    assert store.reads == 1 and waits == []
    assert s.warning.startswith(evidence.UNCHECKED)


def test_after_the_wait_the_evidence_still_says_could_not_be_checked(ev, waits, monkeypatch):
    store = use(monkeypatch, FlakyStore(GREEN, [RuntimeError("timeout")] * 50))
    first = summary().lines()[0]
    assert first.startswith("WARNING: the staging smoke of shop-api v1.4.0 could not be checked: run store acme/runs not readable: timeout")
    assert sum(waits) <= 5 * 60 and store.reads == len(waits) + 1 and len(waits) > 2


def test_a_red_staging_smoke_read_after_a_timeout_still_warns(ev, waits, monkeypatch):
    red = {"runs/2026/10/24/r1.json": dev_rec("r1", f"sha-{E}", staging=stg("red", f"sha-{E}", failing=["t::a"]))}
    use(monkeypatch, FlakyStore(red, [RuntimeError("timeout")]))
    s = summary()
    assert s.warning == "staging smoke red"
    assert s.lines()[0].startswith("WARNING: v1.4.0 of shop-api has no green staging smoke: staging smoke red")


# ---------------- the preview's read is reused ----------------

def test_the_pr_run_reuses_the_previews_read_instead_of_reading_again(ev, waits, monkeypatch):
    store = use(monkeypatch, FlakyStore(GREEN))
    assert summary().warning is None
    store.errors = [RuntimeError("timeout")] * 50                    # the network drops between the preview and the PR
    s = summary()
    assert s.warning is None and s.staging["outcome"] == "passed" and store.reads == 1


def test_an_old_read_or_a_fresh_summary_reads_the_store_again(ev, waits, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(evidence, "now", lambda: clock[0])
    store = use(monkeypatch, FlakyStore(GREEN))
    summary()
    evidence.summary(evidence_svc(), "v1.4.0", f"sha-{E}", fresh=True)
    assert store.reads == 2
    clock[0] += evidence.REUSE_FOR + 1
    summary()
    assert store.reads == 3


def test_an_unreadable_preview_is_not_reused(ev, waits, monkeypatch):
    store = use(monkeypatch, FlakyStore(GREEN, [RuntimeError("HTTP 404")]))
    assert summary().warning.startswith(evidence.UNCHECKED)
    assert summary().warning is None and store.reads == 2


def evidence_svc():
    return {"name": "shop-api", "repo": "acme/shop-api", "image": "ghcr.io/acme/shop-api"}


# ---------------- the PR says how to refresh, and the refresh replaces the evidence ----------------

def test_a_pr_with_unchecked_evidence_says_how_to_refresh_it(at_staging, ev, waits, monkeypatch, capsys):
    ev.commits["v1.3.0"] = EvGh.commit(SHA)
    use(monkeypatch, FlakyStore({}, [RuntimeError("HTTP 404")]))
    opened = []
    monkeypatch.setattr(gitops, "open_pr", lambda repo, branch, title, body: opened.append(body) or "https://github.com/acme/g/pull/19")
    assert promote.main(["todo-api", "--to", "prod", "--pr", "--json", "--repo-dir", str(at_staging)]) == 0
    (body,) = opened
    assert "could not be checked" in body and "`cplat instance promote --refresh-evidence <this PR>`" in body
    data = json.loads(capsys.readouterr().out)
    assert any("cplat instance promote --refresh-evidence 19" in s for s in data["next"])


class PrGh:
    """`promote.gh` for `pr view` and `pr edit`; everything else goes to the fake GitHub of the gitops tests."""

    def __init__(self, inner, body, branch="promote/todo-api-prod", state="OPEN"):
        self.inner, self.body, self.branch, self.state, self.edits = inner, body, branch, state, []

    def __call__(self, args):
        if args[:2] == ["pr", "view"]:
            return json.dumps({"number": 19, "state": self.state, "headRefName": self.branch, "body": self.body,
                               "url": "https://github.com/acme/g/pull/19"})
        if args[:2] == ["pr", "edit"]:
            self.edits.append(args[args.index("--body") + 1])
            return ""
        return self.inner(args)


STALE = ("- todo-api: `1.3.0`\n\n**Production promotion — review carefully.**\n\n## Evidence\n\n"
         "WARNING: the staging smoke of todo-api v1.3.0 could not be checked: run store acme/runs not readable: timeout\n"
         "- smoke (staging): no record (run store acme/runs not readable: timeout)")


def test_refresh_evidence_reads_the_store_again_and_replaces_only_the_evidence(at_staging, gh, ev, waits, monkeypatch, capsys):
    ev.commits["v1.3.0"] = EvGh.commit(SHA)
    green = {"runs/2026/10/24/r1.json": dev_rec("r1", f"sha-{SHA}", staging=stg("passed", f"sha-{SHA}"), repo="acme/todo-api")}
    use(monkeypatch, FlakyStore(green))
    fake = PrGh(gh, STALE.replace("\n", "\r\n"))
    monkeypatch.setattr(promote, "gh", fake)
    assert promote.main(["--refresh-evidence", "19", "--repo-dir", str(at_staging)]) == 0
    (body,) = fake.edits
    head, _, section = body.partition("\n\n## Evidence\n\n")
    assert head == STALE.partition("\n\n## Evidence\n\n")[0]
    assert "WARNING" not in section and "- smoke (staging): passed 3/3" in section and "--refresh-evidence" not in section
    assert "replaced the Evidence section" in capsys.readouterr().out


def test_refresh_evidence_refuses_a_pr_that_is_no_open_prod_promotion(at_staging, gh, ev, monkeypatch):
    monkeypatch.setattr(promote, "gh", PrGh(gh, STALE, branch="promote/todo-api-staging"))
    with pytest.raises(core.PlatformError, match="not an open prod promotion"):
        promote.main(["--refresh-evidence", "19", "--repo-dir", str(at_staging)])
