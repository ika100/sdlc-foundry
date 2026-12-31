"""`cplat spec related "<topic>"`: a bounded list of the specs nearest a topic, for the product-manager's brief.

It replaces `cplat spec list --all` there, whose output grows with every spec (about 25 KB in a repo of 240 specs)."""
import json

import cplat

SPEC = """---
spec_id: {name}
title: {title}
status: {status}
priority: P1
tracks: {tracks}
---

# {num}

## Problem

Something.

## Acceptance criteria

- **AC-{num}.1** {criterion}
- ~~**AC-{num}.2**~~ withdrawn: {withdrawn}

## Non-goals

- None

## Open questions

None.

## Changelog

- 2026-11-01 created
"""


def add_spec(root, name, title, criterion="Given a thing, when it runs, then it works.", status="approved", tracks="[]",
             withdrawn="nothing"):
    d = root / "docs" / "specs" / name
    d.mkdir(parents=True)
    (d / "spec.md").write_text(SPEC.format(name=name, num=name[:3], title=title, criterion=criterion, status=status, tracks=tracks,
                                           withdrawn=withdrawn))


def related(capsys, root, *args):
    capsys.readouterr()
    rc = cplat.main(["spec", "--repo", str(root), "related", *args])
    return rc, capsys.readouterr().out


def make_repo(tmp_path, n=12):
    root = tmp_path / "repo"
    root.mkdir()
    (root / ".platform-settings.yml").write_text("shape: platform\n")
    for i in range(1, n + 1):
        add_spec(root, f"{i:03d}-invoice-{i}", f"Invoice feature {i}", status="done" if i % 2 else "approved")
    add_spec(root, f"{n + 1:03d}-login", "Login page", "Given a user, when logging in, then a session starts.")
    return root


def test_related_lists_matching_specs_newest_first_within_the_limit(tmp_path, capsys):
    root = make_repo(tmp_path)
    rc, out = related(capsys, root, "invoice", "export", "--json")
    rows = json.loads(out)
    assert rc == 0
    assert [r["id"] for r in rows] == ["012-invoice-12", "011-invoice-11", "010-invoice-10", "009-invoice-9", "008-invoice-8"]
    assert set(rows[0]) == {"id", "title", "status"}


def test_related_limit_and_text_output(tmp_path, capsys):
    root = make_repo(tmp_path)
    rc, out = related(capsys, root, "logging", "user", "--limit", "2")
    assert rc == 0
    assert out.splitlines() == ["013-login  approved  Login page"]


def test_related_without_match_prints_nothing(tmp_path, capsys):
    rc, out = related(capsys, make_repo(tmp_path), "kubernetes")
    assert rc == 0 and out.strip() == ""
