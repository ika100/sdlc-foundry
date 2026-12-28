"""Spec 227 acceptance tests, what fails the render and the check (AC-227.3): one line per problem naming the cluster, the file (and
the document's position in a multi-document file) and the reason; render writes no file.

Contract: design.md, "Problems (AC-227.3)": `ERROR: cluster <c>: <path>[ (document <n>)]: <reason>` on stderr of `render.py` and
`render.py --check`, on stdout of `check.py`."""
import re

import pytest

from cluster_fixtures import cluster_repo, render, script, stubs
from support_201 import multi, setup
from support_227 import FINALIZER, HOME, LOCAL, TODO_REPO, app, check, extra, lines, ok_render, one, put, rtree, whole

ERR = "{ERR}"
NOT_APP = "is not an Argo CD Application (apiVersion argoproj.io/v1alpha1, kind Application): found {found}"
BAD_TYPE = "is not a .yaml or .yml file; only Application files belong directly in the extras directory (put other files in a subfolder)"
TAKEN = "Application {name}: the render writes an application of this name ({what})"
FINAL = "Application {name} has the finalizer {entry}; remove it, so that removing the extra deletes nothing"
SECRET = "Secret {name} holds data or stringData; extras take secrets from the secret store through an ExternalSecret"
CM = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "cm"}}


def err(path: str, reason: str, cluster: str = HOME) -> str:
    return f"ERROR: cluster {cluster}: {path}: {reason}"


def pattern(expected: str) -> re.Pattern:
    return re.compile(re.escape(expected).replace(re.escape(ERR), ".+"))


def matches(got: list[str], expected: list[str]) -> bool:
    return len(got) == len(expected) and all(pattern(e).fullmatch(g) for e, g in zip(expected, got, strict=True))


def finalized(name: str, entry: str) -> dict:
    return app(name, metadata={"finalizers": [entry]})


def secret(name: str | None, key: str = "stringData") -> dict:
    meta = {} if name is None else {"name": name}
    return {"apiVersion": "v1", "kind": "Secret", "metadata": meta, key: {"token": "x"}}


def multi_doc(*docs) -> str:
    import yaml
    return "---\n".join(yaml.safe_dump(d, sort_keys=False) for d in docs)


# (id, {file under the extras dir: document or text}, [expected lines], operators, systems); `d` is the extras directory
def cases(d: str):
    return [
        ("invalid-yaml", {"bad.yaml": "a: [1, 2\n"}, [err(f"{d}/bad.yaml", f"is not valid YAML ({ERR})")], ("cloudnative-pg",), None),
        ("invalid-yaml-in-a-subfolder", {"values/bad.yml": "a: [1, 2\n"}, [err(f"{d}/values/bad.yml", f"is not valid YAML ({ERR})")],
         ("cloudnative-pg",), None),
        ("wrong-file-type", {"notes.txt": "hello\n"}, [err(f"{d}/notes.txt", BAD_TYPE)], ("cloudnative-pg",), None),
        ("not-an-application", {"cm.yaml": CM}, [err(f"{d}/cm.yaml", NOT_APP.format(found="v1 ConfigMap"))], ("cloudnative-pg",), None),
        ("no-kind", {"plain.yaml": {"foo": "bar"}}, [err(f"{d}/plain.yaml", NOT_APP.format(found="- -"))], ("cloudnative-pg",), None),
        ("other-api-version", {"old.yaml": {**app("old"), "apiVersion": "argoproj.io/v1beta1"}},
         [err(f"{d}/old.yaml", NOT_APP.format(found="argoproj.io/v1beta1 Application"))], ("cloudnative-pg",), None),
        ("second-document", {"many.yaml": multi_doc(app("one"), CM)},
         [err(f"{d}/many.yaml (document 2)", NOT_APP.format(found="v1 ConfigMap"))], ("cloudnative-pg",), None),
        ("documents-are-counted-with-the-empty-ones", {"many.yaml": "---\n" + multi_doc(app("one")) + "---\n---\n" + multi_doc(CM)},
         [err(f"{d}/many.yaml (document 3)", NOT_APP.format(found="v1 ConfigMap"))], ("cloudnative-pg",), None),
        ("no-name", {"noname.yaml": app(None)}, [err(f"{d}/noname.yaml", "Application has no metadata.name")], ("cloudnative-pg",), None),
        ("wrong-namespace", {"ns.yaml": app("runner", namespace="other")},
         [err(f"{d}/ns.yaml", "Application runner is in namespace other; extras live in argocd")], ("cloudnative-pg",), None),
        ("duplicate-name", {"a.yaml": app("dup"), "b.yaml": app("dup")},
         [err(f"{d}/b.yaml", f"Application dup is already defined in {d}/a.yaml")], ("cloudnative-pg",), None),
        ("duplicate-name-in-one-file", {"many.yaml": multi_doc(app("dup"), app("dup"))},
         [err(f"{d}/many.yaml (document 2)", f"Application dup is already defined in {d}/many.yaml (document 1)")], ("cloudnative-pg",), None),
        ("name-of-the-operators-root", {"r.yaml": app("platform-operators")},
         [err(f"{d}/r.yaml", TAKEN.format(name="platform-operators", what="operators root"))], ("cloudnative-pg",), None),
        ("name-of-the-systems-root", {"r.yaml": app("platform-systems")},
         [err(f"{d}/r.yaml", TAKEN.format(name="platform-systems", what="systems root"))], ("cloudnative-pg",), None),
        ("name-of-the-extras-root", {"r.yaml": app("platform-extras")},
         [err(f"{d}/r.yaml", TAKEN.format(name="platform-extras", what="extras root"))], ("cloudnative-pg",), None),
        ("name-of-an-operator", {"r.yaml": app("operator-cloudnative-pg")},
         [err(f"{d}/r.yaml", TAKEN.format(name="operator-cloudnative-pg", what="operator cloudnative-pg"))], ("cloudnative-pg",), None),
        ("finalizer", {"f.yaml": finalized("runner", FINALIZER)}, [err(f"{d}/f.yaml", FINAL.format(name="runner", entry=FINALIZER))],
         ("cloudnative-pg",), None),
        ("finalizer-with-a-suffix", {"f.yaml": finalized("runner", f"{FINALIZER}/background")},
         [err(f"{d}/f.yaml", FINAL.format(name="runner", entry=f"{FINALIZER}/background"))], ("cloudnative-pg",), None),
        ("secret-in-a-subfolder", {"secrets/s.yaml": secret("token")}, [err(f"{d}/secrets/s.yaml", SECRET.format(name="token"))],
         ("cloudnative-pg",), None),
        ("secret-with-data", {"secrets/s.yaml": secret("token", "data")}, [err(f"{d}/secrets/s.yaml", SECRET.format(name="token"))],
         ("cloudnative-pg",), None),
        ("secret-without-a-name", {"secrets/s.yaml": secret(None)}, [err(f"{d}/secrets/s.yaml", SECRET.format(name="-"))],
         ("cloudnative-pg",), None),
        ("secret-directly-in-the-directory", {"s.yaml": secret("token")},
         [err(f"{d}/s.yaml", NOT_APP.format(found="v1 Secret")), err(f"{d}/s.yaml", SECRET.format(name="token"))], ("cloudnative-pg",), None),
        ("problems-are-sorted-by-path", {"b.yaml": app(None), "a.yaml": app("runner", namespace="other"), "c/bad.yaml": "a: [1\n"},
         [err(f"{d}/a.yaml", "Application runner is in namespace other; extras live in argocd"),
          err(f"{d}/b.yaml", "Application has no metadata.name"), err(f"{d}/c/bad.yaml", f"is not valid YAML ({ERR})")], ("cloudnative-pg",), None),
    ]


SYSTEM_CASE = ("name-of-a-system", {"r.yaml": app("system-todo")}, [err("extras/r.yaml", TAKEN.format(name="system-todo", what="system todo"))],
               ("cloudnative-pg",), {"todo": {"repo": TODO_REPO}})
IDS = [c[0] for c in cases("x")]


def build(repo, cluster, case):
    _, files, _, operators, systems = case
    if cluster:
        setup(repo, multi(operators=operators, systems=systems or {}))
    else:
        put(repo, "cluster.yaml", one(operators=operators, **({"systems": systems} if systems else {})))
    for name, doc in files.items():
        extra(repo, cluster, name, doc)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")


@pytest.fixture()
def repo(shared_renders, tmp_path):
    return cluster_repo(shared_renders, tmp_path)


def problems(text: str) -> list[str]:
    return [ln for ln in lines(text) if ln.startswith(("ERROR: cluster ", "ERROR: extras: "))]


def run_all(repo, expected, others=0):
    before = whole(repo)
    p = render(repo, None)
    assert p.returncode == 1, f"render must fail: {p.stdout}{p.stderr}"
    got = problems(p.stderr)
    assert matches(got, expected), (got, expected)
    assert not [ln for ln in lines(p.stdout) if ln.startswith(("EXTRAS:", "UNMANAGED:"))], "no EXTRAS or UNMANAGED line with a problem"
    assert whole(repo) == before, "render writes no file when an extra has a problem"
    c = render(repo, None, "--check")
    assert c.returncode == 1 and matches(problems(c.stderr), expected), c.stdout + c.stderr
    k = check(repo)
    out = lines(k.stdout)
    assert k.returncode == 1, k.stdout + k.stderr
    assert matches(problems(k.stdout), expected), out
    assert f"FAILED: {len(expected) + others} problem(s)" in out, out
    assert whole(repo) == before, "render --check and check write nothing"


@pytest.mark.parametrize("case", [pytest.param(c, id=c[0]) for c in cases("extras")])
def test_ac_227_3_a_problem_in_a_one_cluster_repo_fails_render_and_check_with_one_line(repo, case):  # AC-227.3
    build(repo, None, case)
    run_all(repo, case[2])


def test_ac_227_3_an_application_with_the_name_of_a_system_the_render_writes_fails(repo, tmp_path, monkeypatch):  # AC-227.3
    stubs(tmp_path, monkeypatch)    # no fixture repo for todo: check.py adds its own `ERROR: todo: cannot read ...`, one more problem
    build(repo, None, SYSTEM_CASE)
    run_all(repo, SYSTEM_CASE[2], others=1)


@pytest.mark.parametrize("case", [pytest.param(c, id=c[0]) for c in cases("clusters/home/extras")])
def test_ac_227_3_a_problem_in_a_clusters_extras_names_that_cluster(repo, case):  # AC-227.3
    build(repo, HOME, case)
    extra(repo, LOCAL, "fine.yaml", app("fine"))
    run_all(repo, case[2])


def test_ac_227_3_the_same_name_in_two_clusters_is_not_a_duplicate(repo):  # AC-227.3
    setup(repo, multi())
    extra(repo, LOCAL, "runner.yaml", app("runner"))
    extra(repo, HOME, "runner.yaml", app("runner"))
    ok_render(repo)
    assert "extras/runner.yaml" in rtree(repo, LOCAL) and "extras/runner.yaml" in rtree(repo, HOME)


def test_ac_227_3_a_problem_in_each_of_two_clusters_gives_a_line_each_in_cluster_order(repo):  # AC-227.3
    setup(repo, multi())
    extra(repo, HOME, "a.yaml", app(None))
    extra(repo, LOCAL, "z.yaml", app("x", namespace="other"))
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    run_all(repo, [err("clusters/local/extras/z.yaml", "Application x is in namespace other; extras live in argocd", LOCAL),
                   err("clusters/home/extras/a.yaml", "Application has no metadata.name", HOME)])


def test_ac_227_3_extras_at_the_top_level_of_a_repo_with_clusters_fail(repo):  # AC-227.3
    setup(repo, multi())
    put(repo, "extras/runner.yaml", app("runner"))
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    run_all(repo, ["ERROR: extras: a repo with clusters keeps extras per cluster in clusters/<name>/extras/"])


def test_ac_227_3_a_cluster_yaml_problem_is_reported_alone_and_extras_are_not_read(repo):  # AC-227.3
    setup(repo, multi())
    ok_render(repo)
    assert rtree(repo, LOCAL), "the valid render wrote rendered/local/"
    setup(repo, {**multi(), "bogus": 1})
    extra(repo, LOCAL, "bad.yaml", app(None))
    before = whole(repo)
    p = render(repo, None)
    assert p.returncode == 1 and lines(p.stderr) == [
        "ERROR: cluster.yaml: unknown key 'bogus' (allowed: cluster, owner, server, org, operators, secretStore, gateway, pullSecret, clusters, systems)"]
    assert whole(repo) == before


def test_ac_227_3_everything_the_rules_allow_renders(repo):  # AC-227.3
    put(repo, "cluster.yaml", one())
    extra(repo, None, "no-namespace.yaml", app("no-namespace", namespace=None))
    extra(repo, None, "other-finalizer.yml", app("kept", metadata={"finalizers": ["example.com/keep"]}))
    extra(repo, None, "operator-kyverno.yaml", app("operator-kyverno"))
    extra(repo, None, "values/values.yaml", {"replicas": 2})
    extra(repo, None, "values/notes.txt", "free text\n")
    extra(repo, None, "secrets/store.yaml", {"apiVersion": "external-secrets.io/v1", "kind": "ExternalSecret", "metadata": {"name": "key"}})
    extra(repo, None, "secrets/no-data.yaml", {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "empty"}})
    extra(repo, None, "empty.yaml", "# nothing here yet\n")
    p = ok_render(repo)
    assert not [ln for ln in lines(p.stderr) if ln.startswith("ERROR")]
    carried = {k for k in rtree(repo) if k.startswith("extras/")}
    assert {"extras/no-namespace.yaml", "extras/other-finalizer.yml", "extras/operator-kyverno.yaml"} <= carried
    assert not [k for k in carried if "/values" in k or "/secrets" in k or k.endswith("notes.txt")], "subfolders are not copied"
    k = check(repo)
    assert k.returncode == 0, k.stdout + k.stderr


def test_ac_227_3_script_check_prints_the_problem_before_any_system_line(repo):  # AC-227.3
    put(repo, "cluster.yaml", one())
    extra(repo, None, "cm.yaml", CM)
    (repo / ".platform-version").write_text("platform: 5.1.0\n")
    p = script(repo, "check.py")
    assert p.returncode == 1
    assert lines(p.stdout)[-1] == "FAILED: 1 problem(s)", p.stdout
