"""Spec 261: `cplat component build docs <id> --start | --check | --restore` (AC-261.6 .. AC-261.9, the build half of AC-261.14).

Seam: `cplat.main(["component", "build", "docs", ...])` on a small real git repo named by its `.copier-answers.yml`, with a fake
`devbox` on PATH that stands for `devbox run openapi-export`. The "agent" is the test: it edits files the way the docs-writer would.
Contract: design.md, "`cplat component build docs <id> --start`", "--check" and "--restore"."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

import cplat
import runs
import waiting
from test_runs import clock, mem, store  # noqa: F401  (fixtures)

SPEC = "007-todos"
BASE_README = """# todo-api

Our own intro.

<!-- docs:features -->
<!-- /docs:features -->

<!-- docs:usage -->
<!-- /docs:usage -->

## Development

Our own dev notes.
"""
PLAIN_README = "# todo-api\n\nOur own intro.\n\n## Development\n\nOur own dev notes.\n"
SPEC_MD = """---
spec_id: 007-todos
title: Todos
status: approved
priority: P1
{field}---

# 007 — Todos

## Problem

People cannot count their todos.

## Stories

As a person, I want a number, so that I know my load.

## Acceptance criteria

- **AC-007.1** Given todos, when `GET /todos/count` is called, then it returns 200 with the number of todos.
- **AC-007.2** Given no todos, when `GET /todos/count` is called, then it returns 200 with 0.
- **AC-007.3** Given an order, when the payment provider confirms it, then the order is stored as paid within 5 seconds.

## Non-goals

- Refunds

## Open questions

None.

## Changelog

- 2026-12-20 created
"""
DESIGN_MD = """# Design — 007 Todos

## Decisions

- The count is a query.

## Contract

`GET /todos/count` answers `{"count": <int>}` with 200.

## Modules

None.
"""
OPENAPI = '{"openapi": "3.1.0", "paths": {"/todos/count": {}}}\n'


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def commit(root: Path, msg: str) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", msg)


def fake_devbox(tmp_path: Path, monkeypatch, *, fail: bool = False) -> Path:
    """A `devbox` that logs its arguments and, for `run openapi-export`, writes docs/openapi.json (or fails with `boom`)."""
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    log = tmp_path / "devbox.log"
    body = 'echo boom >&2; exit 1' if fail else f"mkdir -p docs; printf '%s' '{OPENAPI.strip()}' > docs/openapi.json; echo >> docs/openapi.json"
    script = bindir / "devbox"
    script.write_text(waiting.with_prelude(
        f'#!/bin/sh\necho "$@" >> "{log}"\nif [ "$1 $2" = "run openapi-export" ]; then {body}; fi\nexit 0\n'))
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:" + __import__("os").environ["PATH"])
    return log


def make_repo(tmp_path: Path, monkeypatch, *, template="service-python", readme=BASE_README, field="", script=True,
              design=True, settings=None) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "commit.gpgsign", "false")
    (root / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/{template}\n")
    if readme is not None:
        (root / "README.md").write_text(readme)
    d = root / "docs" / "specs" / SPEC
    d.mkdir(parents=True)
    (d / "spec.md").write_text(SPEC_MD.format(field=field))
    if design:
        (d / "design.md").write_text(DESIGN_MD)
    if script:
        (root / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"openapi-export": ["echo exported"]}}}))
    if settings:
        (root / ".platform-settings.yml").write_text(settings)
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("x = 1\n")
    commit(root, "init")
    git(root, "checkout", "-q", "-b", f"feature/{SPEC}")
    (root / "src" / "app.py").write_text("x = 2\n")
    commit(root, "feat: count")
    return root


def run_docs(root: Path, capsys, mode: str, *extra: str) -> tuple[int, str, str]:
    capsys.readouterr()
    rc = cplat.main(["component", "build", "docs", "007", mode, *extra, "--repo", str(root)])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def start(root: Path, capsys) -> dict:
    rc, out, err = run_docs(root, capsys, "--start", "--json")
    assert rc == 0, out + err
    return json.loads(out)


def check(root: Path, capsys) -> tuple[int, dict]:
    rc, out, _ = run_docs(root, capsys, "--check", "--json")
    return rc, json.loads(out)


def state_file(root: Path) -> Path:
    return root / git(root, "rev-parse", "--git-path", f"cplat-docs-{SPEC}.json").strip()


def features(*ids: str) -> str:
    refs = f" <!-- covers: {', '.join(ids)} -->" if ids else ""
    return f"<!-- docs:features -->\n## Features\n\n- **Count todos** — `GET /todos/count` answers how many exist.{refs}\n<!-- /docs:features -->"


def usage(*ids: str) -> str:
    refs = f"\n<!-- covers: {', '.join(ids)} -->" if ids else ""
    return f"<!-- docs:usage -->\n## Usage\n\n    curl https://host/todos/count{refs}\n<!-- /docs:usage -->"


def write_blocks(root: Path, *ids: str) -> None:
    """The agent fills the two empty blocks of BASE_README."""
    text = (root / "README.md").read_text()
    text = text.replace("<!-- docs:features -->\n<!-- /docs:features -->", features(*ids))
    text = text.replace("<!-- docs:usage -->\n<!-- /docs:usage -->", usage(*ids))
    (root / "README.md").write_text(text)


def write_api(root: Path, *ids: str, link: bool = True) -> None:
    refs = f"\n<!-- covers: {', '.join(ids)} -->" if ids else ""
    (root / "docs" / "api.md").write_text(
        "# API\n\n" + ("[OpenAPI document](openapi.json)\n\n" if link else "") + f"## GET /todos/count\n\nAnswers 200.{refs}\n")


def errors(doc: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for e in doc["errors"]:
        out.setdefault(e["file"], []).append(e["why"])
    return out


def has(doc: dict, file: str, tail: str) -> bool:
    """Some error of `file` ends with `tail` (a file may have several errors)."""
    return any(why.endswith(tail) for why in errors(doc).get(file, []))


@pytest.fixture()
def marks(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(runs, "mark", lambda repo, name: seen.append(name))
    return seen


# ---------------- AC-261.6: --start refuses a spec without a docs step and opens the phase ----------------

def test_start_refuses_when_the_answer_is_none_and_changes_nothing(tmp_path, monkeypatch, capsys, marks):  # AC-261.6
    log = fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, field="docs: none\n")
    rc, out, err = run_docs(root, capsys, "--start")
    assert rc == 1
    assert f"ERROR: {SPEC}: no docs step (docs: none is set in spec.md)" in out + err
    assert git(root, "status", "--porcelain") == "" and not state_file(root).exists()
    assert "build:docs" not in marks and not log.exists()


def test_start_opens_the_build_docs_phase_between_verify_and_image(tmp_path, monkeypatch, capsys, store, clock):  # AC-261.6
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    rid = runs.start("build", repo="acme/todo-api", spec=SPEC)
    monkeypatch.setattr(runs, "current_run", lambda repo: rid)
    start(root, capsys)
    record = runs.active(rid)
    assert record is not None and "build:docs" in [p["name"] for p in record["phases"]]
    order = runs.BUILD_MARKERS
    assert order.index("build:verify") + 1 == order.index("build:docs") == order.index("build:image") - 1


def test_the_brief_holds_criteria_matches_contract_and_diff_summary(tmp_path, monkeypatch, capsys):  # AC-261.6
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    brief = start(root, capsys)
    assert set(brief) == {"spec", "base", "shape", "audience", "openapi", "criteria", "matched", "contract", "diff_stat"}
    assert brief["spec"] == SPEC and brief["shape"] == "service-python" and brief["audience"] == "consumers"
    assert brief["base"] == git(root, "rev-parse", "HEAD").strip()
    assert [c["id"] for c in brief["criteria"]] == ["AC-007.1", "AC-007.2", "AC-007.3"]
    assert "GET /todos/count" in brief["criteria"][0]["text"]
    assert set(brief["matched"]) == {"AC-007.1", "AC-007.2"}
    assert "`GET /todos/count` answers" in brief["contract"] and "The count is a query" not in brief["contract"]
    assert "src/app.py" in brief["diff_stat"]


def test_a_spec_without_a_contract_gets_none(tmp_path, monkeypatch, capsys):  # AC-261.6
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, design=False)
    assert start(root, capsys)["contract"] == "none"


def test_a_website_brief_is_for_users_and_has_no_export(tmp_path, monkeypatch, capsys):  # AC-261.6
    log = fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, template="web-nextjs", script=False)
    brief = start(root, capsys)
    assert brief["audience"] == "users" and brief["shape"] == "web-nextjs" and brief["openapi"] is None
    assert not log.exists()


def test_the_text_brief_prints_the_same_keys(tmp_path, monkeypatch, capsys):  # AC-261.6
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    rc, out, _ = run_docs(root, capsys, "--start")
    assert rc == 0
    for key in ("spec", "base", "shape", "audience", "openapi", "criteria", "matched", "contract", "diff_stat"):
        assert re.search(rf"^{key}:", out, re.M), key


# ---------------- AC-261.8: cplat exports the OpenAPI document before the agent runs ----------------

def test_start_exports_the_document_and_commits_only_that_file(tmp_path, monkeypatch, capsys):  # AC-261.8
    log = fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    before = git(root, "rev-parse", "HEAD").strip()
    brief = start(root, capsys)
    assert "run openapi-export" in log.read_text()
    assert brief["openapi"] == "docs/openapi.json" and (root / "docs" / "openapi.json").read_text() == OPENAPI
    assert git(root, "rev-parse", "HEAD~1").strip() == before
    assert git(root, "log", "-1", "--format=%s").strip() == f"docs(api): export the OpenAPI document for {SPEC}"
    assert git(root, "show", "--name-only", "--format=", "HEAD").split() == ["docs/openapi.json"]
    assert "Signed-off-by:" in git(root, "log", "-1", "--format=%B")
    assert git(root, "status", "--porcelain") == ""


def test_the_state_file_records_the_base_and_the_export_hash(tmp_path, monkeypatch, capsys):  # AC-261.8
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    brief = start(root, capsys)
    state = json.loads(state_file(root).read_text())
    assert state == {"base": git(root, "rev-parse", "HEAD").strip(), "openapi": "docs/openapi.json",
                     "openapi_sha256": hashlib.sha256(OPENAPI.encode()).hexdigest()}
    assert brief["base"] == state["base"]


def test_an_unchanged_export_makes_no_new_commit(tmp_path, monkeypatch, capsys):  # AC-261.8
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    head = git(root, "rev-parse", "HEAD").strip()
    start(root, capsys)
    assert git(root, "rev-parse", "HEAD").strip() == head


def test_a_repo_without_the_recipe_exports_nothing(tmp_path, monkeypatch, capsys):  # AC-261.8
    log = fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, script=False)
    brief = start(root, capsys)
    assert brief["openapi"] is None and not log.exists() and not (root / "docs" / "openapi.json").exists()
    assert json.loads(state_file(root).read_text())["openapi"] is None


def test_a_failing_export_stops_the_step_with_its_last_line(tmp_path, monkeypatch, capsys):  # AC-261.8
    fake_devbox(tmp_path, monkeypatch, fail=True)
    root = make_repo(tmp_path, monkeypatch)
    rc, out, err = run_docs(root, capsys, "--start")
    assert rc == 1 and "openapi-export failed: boom" in out + err


def test_the_agent_may_not_write_the_export(tmp_path, monkeypatch, capsys):  # AC-261.8
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1", "AC-007.2")
    write_api(root, "AC-007.1", "AC-007.2")
    (root / "docs" / "openapi.json").write_text('{"openapi": "3.0.0"}\n')
    rc, doc = check(root, capsys)
    assert rc == 1 and doc["ok"] is False
    assert has(doc, "docs/openapi.json", "written by cplat, not the agent")


def test_api_md_must_link_to_the_export(tmp_path, monkeypatch, capsys):  # AC-261.8
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1", "AC-007.2")
    write_api(root, "AC-007.1", "AC-007.2", link=False)
    rc, doc = check(root, capsys)
    assert rc == 1 and has(doc, "docs/api.md", "must link to openapi.json")


# ---------------- AC-261.7: only the blocks and docs/api.md may change ----------------

def test_blocks_and_api_md_pass_and_are_committed(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1", "AC-007.2")
    write_api(root, "AC-007.1", "AC-007.2")
    rc, doc = check(root, capsys)
    assert rc == 0 and doc["ok"] is True and doc["errors"] == []
    assert sorted(doc["files"]) == ["README.md", "docs/api.md"]
    assert doc["commit"] == git(root, "rev-parse", "HEAD").strip()
    assert git(root, "log", "-1", "--format=%s").strip() == f"docs: user docs for {SPEC}"
    assert "Signed-off-by:" in git(root, "log", "-1", "--format=%B")
    assert git(root, "status", "--porcelain") == ""


def test_text_outside_the_blocks_fails_naming_the_file(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    head = git(root, "rev-parse", "HEAD").strip()
    write_blocks(root, "AC-007.1")
    (root / "README.md").write_text((root / "README.md").read_text().replace("Our own intro.", "A better intro."))
    rc, out, err = run_docs(root, capsys, "--check")
    assert rc == 1
    assert re.search(r"^FAIL README\.md: text outside the docs blocks changed \(first difference at line \d+\)$", out + err, re.M)
    assert git(root, "rev-parse", "HEAD").strip() == head


@pytest.mark.parametrize("path,content", [("src/app.py", "x = 3\n"), ("notes.md", "my notes\n"), ("docs/guide.md", "guide\n")])
def test_any_other_file_fails_naming_it(tmp_path, monkeypatch, capsys, path, content):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1", "AC-007.2")
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    rc, doc = check(root, capsys)
    assert rc == 1 and has(doc, path, "the docs step may change only README.md blocks and docs/api.md")


def test_a_new_block_goes_at_the_end_of_the_readme(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, readme=PLAIN_README)
    start(root, capsys)
    (root / "README.md").write_text(PLAIN_README + "\n" + features("AC-007.1", "AC-007.2") + "\n\n" + usage("AC-007.1") + "\n")
    write_api(root, "AC-007.1", "AC-007.2")
    rc, doc = check(root, capsys)
    assert rc == 0 and doc["ok"] is True


def test_a_new_block_in_the_middle_is_refused(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, readme=PLAIN_README)
    start(root, capsys)
    # the block sits before the last outside line; with the block removed the outside text is byte-equal to PLAIN_README
    (root / "README.md").write_text(PLAIN_README.replace("\n\n## Development", "\n" + features("AC-007.1") + "\n## Development"))
    rc, doc = check(root, capsys)
    assert rc == 1 and has(doc, "README.md", "a new block must be added at the end")
    assert not has(doc, "README.md", "text outside the docs blocks changed")


def test_an_unbalanced_marker_is_refused(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    (root / "README.md").write_text(BASE_README.replace("<!-- /docs:usage -->", ""))
    rc, doc = check(root, capsys)
    assert rc == 1 and any("unbalanced marker" in why for why in errors(doc)["README.md"])


def test_an_unknown_block_is_refused(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, readme=PLAIN_README)
    start(root, capsys)
    (root / "README.md").write_text(PLAIN_README + "\n<!-- docs:extra -->\nmore\n<!-- /docs:extra -->\n")
    rc, doc = check(root, capsys)
    assert rc == 1 and has(doc, "README.md", "unknown block extra")


def test_a_missing_readme_may_be_created_holding_only_blocks(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, readme=None)
    assert not (root / "README.md").exists()
    start(root, capsys)
    (root / "README.md").write_text(features("AC-007.1", "AC-007.2") + "\n\n" + usage("AC-007.1") + "\n")
    write_api(root, "AC-007.1", "AC-007.2")
    rc, doc = check(root, capsys)
    assert rc == 0 and doc["ok"] is True and "README.md" in doc["files"] and doc["errors"] == []
    assert "docs:features" in git(root, "show", "HEAD:README.md")


def test_check_without_start_says_so(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    rc, out, err = run_docs(root, capsys, "--check")
    assert rc == 1 and "ERROR: run --start first" in out + err


def test_restore_puts_every_changed_path_back_and_keeps_the_commits(tmp_path, monkeypatch, capsys):  # AC-261.7
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    head = git(root, "rev-parse", "HEAD").strip()
    (root / "README.md").write_text("replaced\n")
    (root / "src" / "app.py").write_text("x = 99\n")
    (root / "notes.md").write_text("new\n")
    rc, out, _ = run_docs(root, capsys, "--restore")
    assert rc == 0 and "RESTORED 3 file(s)" in out
    assert (root / "README.md").read_text() == BASE_README and (root / "src" / "app.py").read_text() == "x = 2\n"
    assert not (root / "notes.md").exists() and git(root, "status", "--porcelain") == ""
    assert git(root, "rev-parse", "HEAD").strip() == head


# ---------------- AC-261.9: covered and missing criteria ----------------

def test_the_check_lists_the_criteria_the_blocks_cover(tmp_path, monkeypatch, capsys):  # AC-261.9
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1", "AC-007.2")
    write_api(root, "AC-007.1")
    rc, out, _ = run_docs(root, capsys, "--check")
    assert rc == 0
    line = next(ln for ln in out.splitlines() if ln.startswith("OK docs:"))
    assert "covers AC-007.1, AC-007.2" in line or "covers AC-007.1,AC-007.2" in line
    assert line.endswith("missing none")


def test_a_matched_criterion_the_blocks_do_not_name_is_missing_not_a_failure(tmp_path, monkeypatch, capsys):  # AC-261.9
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1")
    write_api(root, "AC-007.1")
    rc, doc = check(root, capsys)
    assert rc == 0 and doc["ok"] is True
    assert doc["covers"] == ["AC-007.1"] and doc["missing"] == ["AC-007.2"]


def test_only_active_criteria_count_as_covered(tmp_path, monkeypatch, capsys):  # AC-261.9
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch)
    start(root, capsys)
    write_blocks(root, "AC-007.1", "AC-007.2", "AC-007.9")
    write_api(root, "AC-007.1")
    _, doc = check(root, capsys)
    assert "AC-007.9" not in doc["covers"] and doc["missing"] == []


# ---------------- AC-261.14: no docs step, no README change ----------------

def test_a_repo_that_opted_out_gets_no_step_and_an_untouched_readme(tmp_path, monkeypatch, capsys):  # AC-261.14
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, field="docs: needed\n", settings="docs: none\n")
    rc, out, err = run_docs(root, capsys, "--start")
    assert rc == 1 and "docs: none is set in .platform-settings.yml" in out + err
    assert (root / "README.md").read_text() == BASE_README and git(root, "status", "--porcelain") == ""


def test_a_shape_without_the_step_gets_none_even_when_the_spec_asks(tmp_path, monkeypatch, capsys):  # AC-261.14
    fake_devbox(tmp_path, monkeypatch)
    root = make_repo(tmp_path, monkeypatch, template="library-python", field="docs: needed\n")
    rc, out, err = run_docs(root, capsys, "--start")
    assert rc == 1 and "library-python has no docs step" in out + err
    assert (root / "README.md").read_text() == BASE_README
