"""#1460: a restore to latest (or to a time after the newest archived WAL) first switches the source's WAL segment and waits until
it is archived, and a restore to latest checks that the copy reached that point before it reports success.

The cluster is `FakeKube` behind backupstate's kubectl seam; psql on a primary answers from `wal_switch` (pg_switch_wal),
`wal_archived` (last_archived_wal) and `wal_position` (pg_current_wal_lsn). Time passes only when the code sleeps (`clock`)."""
import json

import pytest

import cplat
from backup_fixtures import bdoc, clock, cnpg_cluster, kube, make_repo  # noqa: F401  (fixtures)

DEV = {"to": "backups"}


@pytest.fixture()
def repo(tmp_path):
    return make_repo(tmp_path, bdoc(dbb={"dev": DEV, "prod": DEV}))


def restore(repo, capsys, *extra):
    rc = cplat.main(["resource", "restore", "orders-db", "--env", "dev", "--repo-dir", str(repo), *extra])
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def database(kube, latest="2026-10-27T10:41:02Z"):
    kube.healthy_database(windows={"shop-orders-db": "2026-09-27T03:00:12Z"})
    kube.pg_latest = latest

    def appears(k, args):
        k.put("cluster", cnpg_cluster("shop-orders-db-g1"))
    kube.on_apply_k = appears


def index(kube, pred) -> int:
    return next(i for i, (args, _, _) in enumerate(kube.calls) if pred(args))


def switch_index(kube) -> int:
    return index(kube, lambda a: a[0] == "exec" and "pg_switch_wal" in a[-1])


def archived_after(kube, polls: int, old="000000010000000000000008"):
    """last_archived_wal stays at `old` for `polls` reads after the switch, then shows the switched segment."""
    seen = {"n": 0}

    def hook(args, stdin):
        if args[0] == "exec" and "last_archived_wal" in args[-1]:
            seen["n"] += 1
            return 0, (old if seen["n"] <= polls else kube.wal_archived) + "\n", ""
        return None
    kube.hooks.append(hook)


def test_latest_switches_the_wal_on_the_source_primary_before_the_copy_is_made(repo, kube, capsys, clock):
    database(kube)
    rc, out = restore(repo, capsys, "--to", "latest")
    assert rc == 0, out
    args = kube.calls[switch_index(kube)][0]
    assert args[:4] == ["exec", "-n", "shop-dev", "shop-orders-db-1"], "on the active cluster's primary"
    assert switch_index(kube) < index(kube, lambda a: a[0] == "apply" and "-k" in a)
    assert "restored orders-db/dev to latest as shop-orders-db-g1" in out and "WARNING" not in out


def test_latest_waits_until_the_switched_segment_is_archived(repo, kube, capsys, clock):
    database(kube)
    archived_after(kube, polls=3)
    rc, out = restore(repo, capsys, "--to", "latest")
    assert rc == 0 and "WARNING" not in out, out
    assert clock.slept_in("_switch_wal") > 0, "it waited for the archive"
    last_poll = max(i for i, (a, _, _) in enumerate(kube.calls) if a[0] == "exec" and "last_archived_wal" in a[-1])
    assert last_poll < index(kube, lambda a: a[0] == "apply" and "-k" in a), "the copy is made only after the archive"


def test_a_segment_never_archived_is_named_and_a_short_copy_fails(repo, kube, capsys, clock):
    database(kube)
    archived_after(kube, polls=10_000)
    kube.wal_position = "0/6000028"
    rc, out = restore(repo, capsys, "--to", "latest")
    assert rc == 1, out
    assert "000000010000000000000009" in out and "not archived after 3 minutes" in out
    assert "restore incomplete: orders-db/dev" in out and "0/6000028" in out and "0/9000078" in out
    assert "restored orders-db/dev to latest" not in out
    assert clock.slept_in("_switch_wal") <= 3 * 60 + 10, "the wait for the archive is bounded"


def test_a_copy_short_of_the_switch_point_is_a_failure_that_names_the_gap(repo, kube, capsys, clock):
    database(kube)
    kube.wal_position = "0/6000028"
    rc, out = restore(repo, capsys, "--to", "latest")
    assert rc == 1 and "restore incomplete" in out and "ends at WAL position 0/6000028, short of 0/9000078" in out, out
    assert "--discard" in out, "the way out is named"


def test_an_unreachable_source_is_said_and_the_restore_goes_on_with_the_archive(repo, kube, capsys, clock):
    database(kube)
    kube.wal_switch = None
    rc, out = restore(repo, capsys, "--to", "latest")
    assert rc == 0, out
    assert "restored orders-db/dev to latest as shop-orders-db-g1" in out
    assert "WARNING: could not switch the WAL segment" in out and "archived so far (up to 2026-10-27T10:41:02Z)" in out


def test_the_json_report_lists_the_warnings(repo, kube, capsys, clock):
    database(kube)
    kube.wal_switch = None
    rc = cplat.main(["resource", "restore", "orders-db", "--env", "dev", "--repo-dir", str(repo), "--to", "latest", "--json"])
    cap = capsys.readouterr()
    d = json.loads(cap.out)
    assert "WARNING: could not switch" in cap.err, "said on stderr, so stdout stays one JSON document"
    assert rc == 0 and d["result"] == "restored" and len(d["warnings"]) == 1 and "could not switch" in d["warnings"][0]


def test_a_copy_whose_position_cannot_be_read_is_a_warning_not_a_plain_success(repo, kube, capsys, clock):
    database(kube)
    kube.wal_position = ""
    rc, out = restore(repo, capsys, "--to", "latest")
    assert rc == 0 and "WARNING: could not check that shop-orders-db-g1 reached WAL position 0/9000078" in out, out


def test_a_time_after_the_newest_archived_wal_switches_and_then_covers_it(repo, kube, capsys):
    database(kube)

    def advance(args, stdin):          # once the segment is switched and archived, the archive reaches past the asked time
        if args[0] == "exec" and "pg_switch_wal" in args[-1]:
            kube.pg_latest = "2026-10-27T10:45:00Z"
        return None
    kube.hooks.append(advance)
    rc, out = restore(repo, capsys, "--to", "2026-10-27T10:43:00Z")
    assert rc == 0 and "restored orders-db/dev to 2026-10-27T10:43:00Z as shop-orders-db-g1" in out, out
    assert switch_index(kube) < index(kube, lambda a: a[0] == "apply" and "-k" in a)


def test_a_time_inside_the_archive_switches_nothing(repo, kube, capsys):
    database(kube)
    rc, out = restore(repo, capsys, "--to", "2026-10-27T09:59:00Z")
    assert rc == 0, out
    assert not any(a[0] == "exec" and "pg_switch_wal" in a[-1] for a, _, _ in kube.calls)


def test_a_dry_run_names_the_switch_and_does_not_run_it(repo, kube, capsys):
    database(kube)
    rc, out = restore(repo, capsys, "--to", "latest", "--dry-run")
    assert rc == 0 and "switch the WAL segment of shop-orders-db" in out, out
    assert not any(a[0] == "exec" and "pg_switch_wal" in a[-1] for a, _, _ in kube.calls)
