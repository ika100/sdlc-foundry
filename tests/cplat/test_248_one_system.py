"""Spec 248 acceptance tests: one system per repo (AC-248.5) and the steps to split a repo with several (AC-248.6).

Contract: docs/specs/248-.../design.md ("One system per repo", "Split steps"). A system repo with several
`applications/*/system.yaml` is a temporary git repo; the commands run in-process (`cplat.main`) and the renderer runs as a
script, like `devbox run render`. "Changes nothing" is a comparison of the working tree and of `git status`."""
import shutil

import pytest

import cplat
import system_fixtures as sf
from support_248 import ROOT, clean, errors, fixes, renderer, several_line, svc_doc, system_repo, tree

LINE_KEY = "from 6.0 a repo holds one system"


def two(tmp_path, names=("alpha", "beta"), name="shop-gitops", **kw):
    return system_repo(tmp_path, {n: svc_doc(n, f"{n}-api") for n in names}, name, **kw)


def run(capsys, *argv):
    capsys.readouterr()
    rc = cplat.main([str(a) for a in argv])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


# ---------------- AC-248.5: the commands ----------------

COMMANDS = [
    ("system", "status"),
    ("system", "set", "--env", "dev", "--policy", "audit"),
    ("component", "set", "alpha-api", "--env", "A=b"),
    ("component", "remove", "alpha-api"),
    ("component", "add", "newcomer"),
    ("resource", "add", "db", "--type", "database"),
    ("instance", "promote", "alpha-api", "--to", "staging"),
    ("api", "list"),
]


@pytest.mark.parametrize("command", COMMANDS, ids=[" ".join(c[:2]) for c in COMMANDS])
def test_a_repo_with_several_systems_is_refused_with_one_line_and_nothing_changes(tmp_path, capsys, command):  # AC-248.5
    repo = two(tmp_path)
    before, head = tree(repo), sf.git(repo, "rev-parse", "HEAD")
    rc, out, err = run(capsys, *command, "--repo-dir", repo)
    assert rc == 1, out + err
    assert errors(err) == [f"ERROR: {several_line(['alpha', 'beta'])}"], err
    assert fixes(err) == []
    assert tree(repo) == before and clean(repo) and sf.git(repo, "rev-parse", "HEAD") == head


def test_the_refusal_names_every_system_sorted_and_the_count(tmp_path, capsys):  # AC-248.5
    repo = two(tmp_path, ("zeta", "alpha", "mid"))
    rc, _, err = run(capsys, "system", "status", "--repo-dir", repo)
    assert rc == 1 and errors(err) == [f"ERROR: {several_line(['alpha', 'mid', 'zeta'])}"]
    assert "3 systems (alpha, mid, zeta)" in err
    one = system_repo(tmp_path / "one", {"alpha": svc_doc("alpha", "alpha-api")})     # a repo of one system is not refused
    rc, _, err = run(capsys, "api", "list", "--repo-dir", one)
    assert LINE_KEY not in err and rc == 0, err


def test_the_option_that_names_a_system_does_not_reopen_a_repo_of_several(tmp_path, capsys):  # AC-248.5
    repo = two(tmp_path)
    rc, _, err = run(capsys, "system", "status", "--system", "alpha", "--repo-dir", repo)
    assert rc == 1 and errors(err) == [f"ERROR: {several_line(['alpha', 'beta'])}"]


# ---------------- AC-248.5: the renderer and the recipes built on it ----------------

@pytest.mark.parametrize("args", [(), ("--check",)])
def test_the_renderer_refuses_several_systems_before_it_writes_anything(tmp_path, args):  # AC-248.5
    repo = two(tmp_path)
    (repo / "scripts").mkdir()
    shutil.copy(renderer(), repo / "scripts" / "render.py")
    before = tree(repo)
    done = sf.render(repo, *args, script=renderer())
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stderr.strip().splitlines() == [f"ERROR: {several_line(['alpha', 'beta'])}"], done.stderr
    assert tree(repo) == before
    import json                                                        # every recipe that checks a system goes through the renderer
    scripts = json.loads((ROOT / "templates" / "system" / "devbox.json").read_text())["shell"]["scripts"]
    assert "render.py" in scripts["render"] and "render.py --check" in scripts["render-check"]
    for recipe in ("validate", "test-fast"):
        assert "render.py --check" in scripts[recipe], recipe
    assert "devbox run validate" in scripts["quality"] and "devbox run validate" in scripts["ci"]


# ---------------- AC-248.6: the steps to split ----------------

def blocks(err: str):
    """The message of the refusal as lines (after `ERROR: `), and the lines of each `<s> moves to ...` block."""
    assert "ERROR: " in err, f"no error was printed: {err!r}"
    lines = err.split("ERROR: ", 1)[1].splitlines()
    out, current = {}, None
    for ln in lines[1:]:
        if " moves to " in ln and not ln.startswith(" "):
            current = ln.split()[0]
            out[current] = [ln]
        elif current:
            out[current].append(ln)
    return lines, out


def check_block(lines, system, owner, keeper, components):
    h = lines[0]
    assert h == f"{system} moves to {owner}/{system}-gitops ({keeper} stays here):", h
    steps = [ln.strip() for ln in lines[1:] if ln.strip()]
    slug = f"{owner}/{system}-gitops"
    want = [f"1. create {slug} and copy applications/{system}/ into it",
            f"2. run devbox run render in {slug} and compare its applications/{system}/ with applications/{system}/ here",
            f"3. in the cluster repo: /cluster:remove {system}, then /cluster:add {slug} (the application names stay the same)"]
    assert steps[:3] == want, steps
    adds = [s for s in steps[3:] if s.startswith("4.")]
    assert [c for c in components if any(f"/component:add {c} --system {slug}" in a for a in adds)] == components, adds
    assert len(adds) == len(components)
    last = steps[-1]
    assert last.startswith(f"5. only after the cluster's system-{system} application is synced from {slug}, remove applications/{system}/ here"), last
    assert f"removing it earlier lets Argo CD prune the workloads of {system}" in last
    assert steps.index(adds[-1]) < steps.index(last)


def three(tmp_path, name):
    docs = {"alpha": svc_doc("alpha", "a1"), "shop": svc_doc("shop", "s1"), "zeta": svc_doc("zeta", "z1")}
    docs["alpha"]["components"]["a2"] = dict(docs["alpha"]["components"]["a1"], repo="acme/a2", image="ghcr.io/acme/a2")
    return system_repo(tmp_path, docs, name, src="templates/gitops-app", shape="gitops-app")     # a 5.x repo with several systems


@pytest.mark.parametrize("flags", [(), ("--migrate",), ("--dry-run",), ("--migrate", "--dry-run")])
def test_the_update_refuses_and_prints_one_block_per_system_that_moves(tmp_path, capsys, flags):  # AC-248.6
    repo = three(tmp_path, "shop-gitops")
    before, head = tree(repo), sf.git(repo, "rev-parse", "HEAD")
    rc, out, err = run(capsys, "platform", "update", "--repo", repo, *flags)
    assert rc == 1, out + err
    lines, found = blocks(err)
    assert lines[0] == "this repo holds 3 systems (alpha, shop, zeta): a repo holds one system from 6.0; nothing was changed. Split it first:"
    assert list(found) == ["alpha", "zeta"]                                  # the repo carries "shop": it stays; the others in name order
    check_block(found["alpha"], "alpha", "acme", "shop", ["a1", "a2"])
    check_block(found["zeta"], "zeta", "acme", "shop", ["z1"])
    assert tree(repo) == before and clean(repo) and sf.git(repo, "rev-parse", "HEAD") == head


def test_the_system_that_stays_is_the_first_by_name_when_the_repo_carries_no_name(tmp_path, capsys):  # AC-248.6
    repo = three(tmp_path, "monorepo")
    rc, _, err = run(capsys, "platform", "update", "--repo", repo, "--dry-run")
    lines, found = blocks(err)
    assert rc == 1 and list(found) == ["shop", "zeta"]
    check_block(found["shop"], "shop", "acme", "alpha", ["s1"])
    check_block(found["zeta"], "zeta", "acme", "alpha", ["z1"])


def test_the_owner_comes_from_the_answers_when_the_repo_has_no_origin(tmp_path, capsys):  # AC-248.6
    repo = system_repo(tmp_path, {"alpha": svc_doc("alpha", "a1"), "beta": svc_doc("beta", "b1")}, "alpha-gitops", owner="other-org", origin=False,
                       src="templates/gitops-app", shape="gitops-app")
    rc, _, err = run(capsys, "platform", "update", "--repo", repo)
    lines, found = blocks(err)
    assert rc == 1 and list(found) == ["beta"]
    check_block(found["beta"], "beta", "other-org", "alpha", ["b1"])


def test_the_split_steps_are_one_function_the_migration_of_spec_247_reuses(tmp_path):  # AC-248.6
    import importlib
    splitsteps = importlib.import_module("splitsteps")
    assert splitsteps.refusal(system_repo(tmp_path / "one", {"alpha": svc_doc("alpha", "a1")})) is None
    err = splitsteps.refusal(three(tmp_path / "three", "shop-gitops"))
    assert err is not None and str(err).startswith("this repo holds 3 systems (alpha, shop, zeta)")
    assert not err.hint
