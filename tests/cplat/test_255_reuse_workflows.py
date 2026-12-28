"""Spec 255 acceptance tests: main reuses the PR's tested image when the trees match (workflow structure of the six image templates).

Seams: each template's `ci.yml` read as YAML with the Copier escapes undone (`shapes.workflow`), the `${{ }}` expressions of
`PUSH_DIGEST` and the docker matrix evaluated by a small interpreter for the subset the contract uses, and the main-ci step run
with a fake `curl` on the job names a reused run shows. AC-255.7 (the pin within 60 s) is measured in a recorded journey; the test
here pins what makes it possible: the reuse job runs beside `changes`, the gates need nothing else, the critical path is 4 jobs.
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import pytest
import yaml

import core  # noqa: F401  (puts scripts/ on sys.path)
import shapes  # noqa: E402
from test_1375_ci_docs_and_tags import _run, run_main_ci  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates"
IMAGE = ["service-python", "service-go", "service-java", "service-typescript", "service-dotnet", "web-nextjs"]
OTHERS = ["library-python", "library-java", "library-typescript", "library-dotnet", "gitops-app"]
GATES = ["quality", "test", "security", "ci-extra"]

PUSH_DIGEST = ("${{ github.event_name == 'push' && (github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/v')) || "
               "github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository && "
               "github.actor != 'dependabot[bot]' }}")
MATRIX = ("${{ fromJSON(vars.CI_DOCKER_MATRIX || (github.event_name == 'push' && (github.ref == 'refs/heads/main' || "
          "startsWith(github.ref, 'refs/tags/v')) || github.event_name == 'pull_request' && "
          "github.event.pull_request.head.repo.full_name == github.repository && github.actor != 'dependabot[bot]') && "
          "'[{\"arch\":\"amd64\",\"runner\":\"ubuntu-latest\"},{\"arch\":\"arm64\",\"runner\":\"ubuntu-24.04-arm\"}]' || "
          "'[{\"arch\":\"amd64\",\"runner\":\"ubuntu-latest\"}]') }}")
# !cancelled(): `reuse` is skipped on a PR, which would skip this job through its implicit success() (found by a real run)
IMAGE_RECORD_IF = ("${{ !cancelled() && github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == "
                   "github.repository && github.actor != 'dependabot[bot]' && needs.docker.result == 'success' }}")
DOCKER_NAME = ("${{ needs.reuse.outputs.reuse == 'true' && format('docker ({0}, reused from PR #{1} run {2})', matrix.arch, "
               "needs.reuse.outputs.pr, needs.reuse.outputs.run) || format('docker ({0})', matrix.arch) }}")


def wf_path(template: str) -> Path:
    return TEMPLATES / template / ".github" / "workflows" / "ci.yml"


def base_text(rel: str) -> str:
    """A file as it was before the build of this spec began (the parent of the commit that first added plan.md; a ref such as
    `main` can lag behind the branch point), so what the spec changes is compared against what it was."""
    import subprocess
    first = subprocess.run(["git", "log", "--reverse", "--format=%H", "--", "docs/specs/255-main-reuses-the-pr-s-ci-when-the-trees/plan.md"],
                           cwd=ROOT, capture_output=True, text=True).stdout.split()
    if not first:
        pytest.skip("no history to compare with")
    # main moves on (a dependabot pin in a library workflow): the newest main commit in this history is the baseline when known
    mb = subprocess.run(["git", "merge-base", "HEAD", "origin/main"], cwd=ROOT, capture_output=True, text=True)
    ref = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else f"{first[0]}^"
    show = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=ROOT, capture_output=True, text=True)
    assert show.returncode == 0, show.stderr
    return show.stdout


def base_workflow(rel: str) -> dict:
    return yaml.safe_load(base_text(rel).replace("${{ '{{' }}", "${{").replace("{{ '}}' }}", "}}"))


def wf(template: str) -> dict:
    return shapes.workflow(wf_path(template))


class Jobs(dict):
    def __missing__(self, key):
        raise AssertionError(f"the workflow has no job {key!r}")


def jobs(template: str) -> dict:
    return Jobs(wf(template)["jobs"])


def needs(job: dict) -> list[str]:
    n = job.get("needs") or []
    return [n] if isinstance(n, str) else list(n)


def norm(text: str) -> str:
    return " ".join(str(text).split())


def steps_of(job: dict) -> list[dict]:
    return job["steps"]


def uses(job: dict, action: str) -> list[dict]:
    return [s for s in steps_of(job) if action in str(s.get("uses", ""))]


def cond(step: dict) -> str:
    return str(step.get("if", ""))


def evaluate(expr: str, ctx: dict) -> object:
    """The `${{ }}` subset of the contract: ==, !=, &&, ||, parentheses, startsWith, fromJSON, string literals, context names."""
    m = re.fullmatch(r"\$\{\{\s*(.*?)\s*\}\}", norm(expr))
    if m is None:                                                       # a literal, as today's job names are
        return expr
    body = m.group(1)
    parts = re.split(r"('(?:[^']|'')*')", body)
    py = []
    for i, p in enumerate(parts):
        if i % 2:
            py.append(repr(p[1:-1].replace("''", "'")))
            continue
        p = p.replace("&&", " and ").replace("||", " or ")
        p = re.sub(r"!(?!=)", " not ", p)
        p = re.sub(r"\btrue\b", "True", p)
        p = re.sub(r"\bfalse\b", "False", p)
        p = re.sub(r"\bfromJSON\(", "_json(", p)
        p = re.sub(r"\bstartsWith\(", "_sw(", p)
        p = re.sub(r"\bformat\(", "_fmt(", p)
        p = re.sub(r"\b(?:github|vars|env|needs|matrix)(?:\.[\w-]+)*(?:\.[\w-]+)", lambda m: f"_ctx[{m.group(0)!r}]", p)
        py.append(p)
    import json

    def fmt(s, *a):
        for k, v in enumerate(a):
            s = s.replace("{" + str(k) + "}", str(v))
        return s
    return eval("".join(py), {"_ctx": ctx, "_json": json.loads, "_sw": str.startswith, "_fmt": fmt})  # noqa: S307  (own files)


def ctx(event: str, ref: str = "refs/heads/feature/x", head_repo: str = "o/r", actor: str = "alice", var: str = "",
        private: bool = False, owner: str = "Organization", reuse: str = "", pr: str = "", run: str = "", arch: str = "amd64",
        push_digest: str = "true") -> dict:
    return {"github.event_name": event, "github.ref": ref, "github.repository": "o/r", "github.actor": actor,
            "github.event.pull_request.head.repo.full_name": head_repo, "vars.CI_DOCKER_MATRIX": var,
            "github.event.repository.private": private, "github.event.repository.owner.type": owner,
            "env.PUSH_DIGEST": push_digest, "env.REUSED": "false", "needs.reuse.outputs.reuse": reuse, "needs.reuse.outputs.pr": pr,
            "needs.reuse.outputs.run": run, "matrix.arch": arch}


# ---------------- AC-255.1 / AC-255.2: the PR pushes by digest, builds both architectures ----------------

@pytest.mark.parametrize("template", IMAGE)
def test_the_workflow_env_decides_who_pushes_ac_255_1(template):  # AC-255.1
    env = wf(template)["env"]
    assert "PUSH_DIGEST" in env, "no PUSH_DIGEST in the workflow env"
    assert norm(env["PUSH_DIGEST"]) == norm(PUSH_DIGEST)
    assert "pull_request" not in env["PUBLISH"]                       # PUBLISH (tags, manifest) is unchanged
    for event, c, want in [
        ("pull_request", ctx("pull_request"), True),
        ("pull_request", ctx("pull_request", head_repo="fork/r"), False),      # a fork has no packages: write
        ("pull_request", ctx("pull_request", actor="dependabot[bot]"), False),
        ("push", ctx("push", ref="refs/heads/main"), True),
        ("push", ctx("push", ref="refs/tags/v1.2.3"), True),
        ("push", ctx("push", ref="refs/heads/other"), False),
    ]:
        assert bool(evaluate(env["PUSH_DIGEST"], c)) is want, (event, c)


@pytest.mark.parametrize("template", IMAGE)
def test_a_same_repository_pr_builds_both_architectures_a_fork_amd64_alone_ac_255_1(template):  # AC-255.1
    docker = jobs(template)["docker"]
    include = docker["strategy"]["matrix"]["include"]
    assert norm(include) == norm(MATRIX)
    assert "fromJSON(vars.CI_DOCKER_MATRIX || (github.event_name == 'push'" in include        # AC-064.3 prefix
    both = [{"arch": "amd64", "runner": "ubuntu-latest"}, {"arch": "arm64", "runner": "ubuntu-24.04-arm"}]
    assert evaluate(include, ctx("pull_request")) == both
    assert evaluate(include, ctx("pull_request", var='[{"arch":"amd64","runner":"lan"}]')) == [{"arch": "amd64", "runner": "lan"}]
    amd = [{"arch": "amd64", "runner": "ubuntu-latest"}]
    assert evaluate(include, ctx("pull_request", head_repo="fork/r")) == amd         # AC-255.2
    assert evaluate(include, ctx("pull_request", actor="dependabot[bot]")) == amd    # AC-255.2
    assert evaluate(include, ctx("push", ref="refs/heads/main")) == both


@pytest.mark.parametrize("template", IMAGE)
def test_the_pr_build_pushes_by_digest_only_and_scans_ac_255_1(template):  # AC-255.1
    docker = jobs(template)["docker"]
    assert docker["permissions"] == {"contents": "read", "packages": "write", "id-token": "write", "attestations": "write"}
    builds = uses(docker, "docker/build-push-action")
    assert len(builds) == 2
    for b in builds:
        out = b["with"]["outputs"]
        assert "push-by-digest=true" in out and "push=${{ env.PUSH_DIGEST }}" in out and "name=ghcr.io/${{ github.repository }}" in out
        assert "tags=" not in out                                                     # digest only, no tag
    assert "env.PUSH_DIGEST" in str(builds[0]["continue-on-error"])
    assert "env.PUSH_DIGEST == 'true'" in cond(uses(docker, "docker/login-action")[0])
    for s in uses(docker, "aquasecurity/trivy-action"):                               # scan and SBOM per architecture
        assert "env.PUSH_DIGEST == 'true'" in cond(s)
    exports = [s for s in steps_of(docker) if s.get("name") == "Export digest"]
    assert len(exports) == 1 and "env.PUSH_DIGEST == 'true'" in cond(exports[0])
    up = [s for s in uses(docker, "actions/upload-artifact") if str(s["with"]["name"]).startswith("digests-")]
    assert len(up) == 1 and "env.PUSH_DIGEST == 'true'" in cond(up[0])
    scan = uses(docker, "aquasecurity/trivy-action")[0]
    assert norm(scan["with"]["exit-code"]) == "${{ startsWith(github.ref, 'refs/tags/v') && '1' || '0' }}"   # report only off a tag


@pytest.mark.parametrize("template", IMAGE)
def test_the_image_record_job_writes_the_record_artifact_ac_255_1(template):  # AC-255.1
    js = jobs(template)
    rec = js["image-record"]
    assert rec["name"] == "image-record (digests, commit and tree for main's reuse)"
    assert needs(rec) == ["docker"] and norm(rec["if"]) == IMAGE_RECORD_IF
    assert rec["permissions"] == {"contents": "read"}
    st = steps_of(rec)
    assert "actions/checkout" in st[0]["uses"]
    dl = uses(rec, "actions/download-artifact")[0]["with"]
    assert dl["pattern"] == "digests-*" and dl["path"] == "/tmp/digests" and not dl.get("merge-multiple")
    run = next(s for s in st if "image-reuse.sh record" in str(s.get("run")))
    assert run["run"].strip() == "bash scripts/image-reuse.sh record"
    assert run["env"]["DIGESTS_DIR"] == "/tmp/digests" and run["env"]["PR_NUMBER"] == "${{ github.event.pull_request.number }}"
    up = uses(rec, "actions/upload-artifact")[0]["with"]
    assert up["name"] == "image-record" and up["path"] == "image-record.json"
    assert up["if-no-files-found"] == "error" and up["retention-days"] == 30


@pytest.mark.parametrize("template", IMAGE)
def test_a_fork_or_dependabot_pr_builds_amd64_and_pushes_nothing_ac_255_2(template):  # AC-255.2
    wfd = wf(template)
    docker = wfd["jobs"]["docker"]
    amd = [{"arch": "amd64", "runner": "ubuntu-latest"}]
    for c in (ctx("pull_request", head_repo="fork/r"), ctx("pull_request", actor="dependabot[bot]")):
        assert evaluate(docker["strategy"]["matrix"]["include"], c) == amd
        for b in uses(docker, "docker/build-push-action"):
            name = re.search(r"push=\$\{\{ env\.(\w+) \}\}", b["with"]["outputs"]).group(1)
            assert not evaluate(wfd["env"][name], c), name                       # the build does not push
    rec = wfd["jobs"].get("image-record")
    if rec is not None:                                                          # a fork's run writes no record
        assert "head.repo.full_name == github.repository" in rec["if"] and "github.actor != 'dependabot[bot]'" in rec["if"]
    for gate in ("docker-publish", "pin-dev", "release-image"):
        assert "image-record" not in needs(wfd["jobs"][gate])


@pytest.mark.parametrize("template", IMAGE)
def test_the_record_job_is_for_same_repository_pull_requests_only_ac_255_1(template):  # AC-255.1
    rec = jobs(template)["image-record"]
    assert "github.event_name == 'pull_request'" in rec["if"]                       # main and tags write no record


# ---------------- AC-255.3 / AC-255.5 / AC-255.9: the reuse job ----------------

@pytest.mark.parametrize("template", IMAGE)
def test_the_reuse_job_decides_beside_the_changes_job_ac_255_3(template):  # AC-255.3
    js = jobs(template)
    reuse = js["reuse"]
    assert reuse["name"] == "reuse (the PR's tested image when the trees match)"
    assert reuse["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    assert needs(reuse) == []                                                      # parallel with `changes`
    assert reuse["permissions"] == {"contents": "read", "actions": "read", "pull-requests": "read", "packages": "read",
                                    "attestations": "read"}
    assert set(reuse["outputs"]) == {"reuse", "pr", "run", "run_url", "tree", "digests", "archs"}
    for k, v in reuse["outputs"].items():
        assert v == f"${{{{ steps.decide.outputs.{k} }}}}"
    co = steps_of(reuse)[0]
    assert "actions/checkout" in co["uses"] and "scripts/image-reuse.sh" in str(co["with"]["sparse-checkout"])
    assert co["with"]["sparse-checkout-cone-mode"] is False
    decide = next(s for s in steps_of(reuse) if s.get("id") == "decide")
    assert decide["run"].strip() == "bash scripts/image-reuse.sh decide"
    assert decide["timeout-minutes"] == 1
    assert set(decide["env"]) >= {"GH_TOKEN", "IMAGE", "MATRIX", "ATTEST"}
    assert decide["env"]["IMAGE"] == "ghcr.io/${{ github.repository }}"


@pytest.mark.parametrize("template", IMAGE)
def test_every_gate_and_docker_wait_for_reuse_and_changes_ac_255_3(template):  # AC-255.3
    js = jobs(template)
    for name in [*GATES, "docker"]:
        assert sorted(needs(js[name])) == ["changes", "reuse"], name
        assert "!cancelled()" in js[name]["if"], name            # on a PR `reuse` is skipped: the gates still run (AC-255.5)


@pytest.mark.parametrize("template", IMAGE)
def test_the_reuse_step_tolerates_a_failed_or_hung_lookup_ac_255_3(template):  # AC-255.3
    reuse = jobs(template)["reuse"]
    decide = next(s for s in steps_of(reuse) if s.get("id") == "decide")
    assert decide["continue-on-error"] is True and decide["timeout-minutes"] == 1
    login = uses(reuse, "docker/login-action")[0]
    assert login["continue-on-error"] is True
    last = steps_of(reuse)[-1]
    assert last["if"] == "steps.decide.outcome != 'success'" and "full run: lookup did not finish" in last["run"]
    assert "$GITHUB_STEP_SUMMARY" in last["run"]


@pytest.mark.parametrize("template", IMAGE)
def test_a_full_run_runs_every_job_as_today_ac_255_5(template):  # AC-255.5
    js = jobs(template)
    assert js["docker"]["strategy"]["fail-fast"] is False
    for gate in [*GATES, "docker"]:           # no condition on a reuse result: a missing decision runs every job
        assert "!cancelled()" in js[gate]["if"], gate
        assert "needs.reuse" not in js[gate]["if"], gate


@pytest.mark.parametrize("template", IMAGE)
def test_empty_reuse_outputs_give_todays_names_and_no_reuse_ac_255_5(template):  # AC-255.5
    js, base = jobs(template), base_workflow(f"templates/{template}/.github/workflows/ci.yml")["jobs"]
    for name in [*GATES, "docker"]:
        for out in ("", None):                    # the job was skipped or failed: its outputs are empty
            c = ctx("push", ref="refs/heads/main", reuse=out if out is not None else "")
            today = base[name]["name"].replace("${{ matrix.arch }}", c["matrix.arch"])     # same matrix context for both names
            assert evaluate(js[name]["name"], c) == evaluate(today, c), name      # today's literal name
        env = (js[name].get("env") or {}).get("REUSED")
        if env is not None:
            assert evaluate(env, ctx("push", ref="refs/heads/main")) is False, name           # every step runs


@pytest.mark.parametrize("template", IMAGE)
def test_attestations_are_made_and_verified_where_github_stores_them_ac_255_9(template):  # AC-255.9
    js = jobs(template)
    decide = next(s for s in steps_of(js["reuse"]) if s.get("id") == "decide")
    attest_env = norm(decide["env"]["ATTEST"])
    assert "github.event.repository.private == false" in attest_env and "github.event.repository.owner.type == 'Organization'" in attest_env
    docker = js["docker"]
    att = [s for s in uses(docker, "actions/attest-build-provenance")]
    assert len(att) == 1
    a = att[0]
    assert a["uses"].startswith("actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8")
    assert a["with"]["push-to-registry"] is True and a["continue-on-error"] is True
    assert a["with"]["subject-name"] == "ghcr.io/${{ github.repository }}"
    build = next(s for s in steps_of(docker) if s.get("name") == "Image digest")
    assert build["id"] == "build" and a["with"]["subject-digest"] == "${{ steps.build.outputs.digest }}"    # the digest built
    notes = [s for s in steps_of(docker) if "no provenance attestation (user-owned private repository, #1365)" in str(s.get("run"))]
    assert len(notes) == 1
    note = notes[0]

    def runs(step, **kw):
        c = ctx("pull_request", **kw)
        return bool(evaluate(f"${{{{ {cond(step)} }}}}", c))

    for kw, attests in [({}, True), ({"private": True, "owner": "Organization"}, True), ({"private": True, "owner": "User"}, False),
                        ({"private": False, "owner": "User"}, True)]:
        assert runs(a, **kw) is attests, kw                                       # not in a user-owned private repository
        assert runs(note, **kw) is (not attests), kw                              # there the notice runs instead
    assert not runs(a, head_repo="fork/r", push_digest="false") and not runs(note, head_repo="fork/r", push_digest="false")
    assert not bool(evaluate(f"${{{{ {cond(a)} }}}}", ctx("push", ref="refs/heads/main")))      # a PR step only


# ---------------- AC-255.4 / AC-255.6: the reused jobs ----------------

@pytest.mark.parametrize("template", IMAGE)
def test_reused_gates_conclude_success_under_their_fixed_name_ac_255_4(template):  # AC-255.4 and AC-255.6
    js = jobs(template)
    for gate in GATES:
        job = js[gate]
        # fixed: GitHub reports a skipped job's computed name as raw text, so a required check would never appear (#1689)
        assert "${{" not in norm(job["name"]) and job["name"].split(" ")[0] == gate
        assert job["env"]["REUSED"] == "${{ needs.reuse.outputs.reuse == 'true' }}"
        first, rest = steps_of(job)[0], steps_of(job)[1:]
        assert first["name"] == "Reused from the PR run" and first["if"] == "env.REUSED == 'true'"
        assert first["env"]["RUN_URL"] == "${{ needs.reuse.outputs.run_url }}" and "$GITHUB_STEP_SUMMARY" in first["run"]
        assert rest and all("env.REUSED != 'true'" in cond(s) for s in rest), [s for s in rest if "env.REUSED != 'true'" not in cond(s)]


@pytest.mark.parametrize("template", IMAGE)
def test_the_gate_run_strings_stay_for_the_doctor_ac_255_10(template):  # AC-255.10
    js = jobs(template)
    runs = [str(s["run"]).strip() for g in GATES for s in steps_of(js[g]) if str(s.get("run", "")).startswith("devbox run ")]
    assert {"devbox run quality", "devbox run test", "devbox run security"} <= set(runs)
    assert all(re.fullmatch(r"devbox run [\w-]+", r) for r in runs)
    import gates
    assert {"quality", "test", "security"} <= set(gates.workflow_gates(_repo_with(template)))


def _repo_with(template: str) -> Path:
    import tempfile
    d = Path(tempfile.mkdtemp()) / ".github" / "workflows"
    d.mkdir(parents=True)
    (d / "ci.yml").write_text(wf_path(template).read_text().replace("${{ '{{' }}", "${{").replace("{{ '}}' }}", "}}"))
    return d.parent.parent


@pytest.mark.parametrize("template", IMAGE)
def test_reused_docker_jobs_keep_their_architecture_in_the_name_ac_255_4(template):  # AC-255.4
    docker = jobs(template)["docker"]
    assert norm(docker["name"]) == norm(DOCKER_NAME)
    assert docker["env"]["REUSED"] == "${{ needs.reuse.outputs.reuse == 'true' }}"
    steps = steps_of(docker)
    plain = [s for s in steps if "actions/checkout" in str(s.get("uses")) or s.get("run", "").strip() == "bash scripts/accepted-cves.sh"]
    assert len(plain) == 2 and all("if" not in s for s in plain)                      # AC-232.2: the check has no `if`
    for action in ("docker/setup-buildx-action", "docker/build-push-action", "aquasecurity/trivy-action"):
        assert all("env.REUSED != 'true'" in cond(s) for s in uses(docker, action)), action
    for s in uses(docker, "astral-sh/setup-uv"):                                      # every other step of a reused leg is skipped
        assert "env.REUSED != 'true'" in cond(s)
    for name in ("Pause before the retry", "Show the scan findings"):
        step = next((s for s in steps if s.get("name") == name), None)
        assert step is not None and "env.REUSED != 'true'" in cond(step), name
    for s in steps:
        if s.get("id") == "app":
            assert "env.REUSED != 'true'" in cond(s)
    # the digest export and its artifact run in both modes: docker-publish reads the digests-<arch> artifact either way
    export = next(s for s in steps if s.get("name") == "Export digest")
    assert "REUSED" not in cond(export) and "env.PUSH_DIGEST == 'true'" in cond(export)
    digest_up = [s for s in uses(docker, "actions/upload-artifact") if str(s["with"]["name"]).startswith("digests-")]
    assert len(digest_up) == 1 and "REUSED" not in cond(digest_up[0])
    sbom_ups = [s for s in uses(docker, "actions/upload-artifact") if str(s["with"]["name"]).startswith(("image-scan-", "sbom-"))]
    assert len(sbom_ups) == 2 and all("env.REUSED != 'true'" in cond(s) for s in sbom_ups)
    reused = next(s for s in steps if s.get("id") == "reused")
    assert reused["if"] == "env.REUSED == 'true'"
    assert reused["env"]["DIGESTS"] == "${{ needs.reuse.outputs.digests }}" and reused["env"]["ARCH"] == "${{ matrix.arch }}"
    assert "sha256:[0-9a-f]{64}" in reused["run"] and "digest=" in reused["run"]
    digest = next(s for s in steps if s.get("name") == "Image digest")
    assert ("steps.reused.outputs.digest || steps.build-retry.outputs.digest || steps.build-try.outputs.digest"
            in digest["run"])


@pytest.mark.parametrize("template", IMAGE)
def test_the_reused_image_is_rescanned_off_the_critical_path_ac_255_4(template):  # AC-255.4
    js = jobs(template)
    keys = list(js)
    assert keys[keys.index("docker") + 1] == "image-scan"
    scan = js["image-scan"]
    assert scan["name"] == "image-scan (${{ matrix.arch }}, reused image)"
    assert needs(scan) == ["reuse"] and scan["if"] == "needs.reuse.outputs.reuse == 'true'"
    assert scan["permissions"] == {"contents": "read", "packages": "read"}
    assert norm(scan["strategy"]["matrix"]["arch"]) == "${{ fromJSON(needs.reuse.outputs.archs || '[\"amd64\"]') }}"
    runs = [str(s.get("run", "")).strip() for s in steps_of(scan)]
    assert "bash scripts/accepted-cves.sh" in runs
    trivy = uses(scan, "aquasecurity/trivy-action")
    assert len(trivy) == 2
    for t in trivy:
        assert t["env"]["TRIVY_PLATFORM"] == "linux/${{ matrix.arch }}"
    vuln = next(t for t in trivy if t["with"]["format"] == "json")
    assert vuln["with"]["trivyignores"] == ".trivyignore.yaml" and str(vuln["with"]["exit-code"]) == "0"
    names = {s["with"]["name"]: s["with"] for s in uses(scan, "actions/upload-artifact")}
    assert set(names) == {"image-scan-${{ matrix.arch }}", "sbom-${{ matrix.arch }}"}
    assert names["sbom-${{ matrix.arch }}"]["retention-days"] == 90
    assert "image-scan" not in needs(js["docker-publish"]) and "image-scan" not in needs(js["pin-dev"])


@pytest.mark.parametrize("template", IMAGE)
def test_publish_and_pin_dev_run_only_on_a_full_run_ac_255_4(template):  # AC-255.4
    js = jobs(template)
    assert "needs.reuse.outputs.reuse != 'true'" in js["docker-publish"]["if"]     # skipped on reuse, and pin-dev with it
    assert "reuse" in js and "image-scan" in js                                    # the new jobs stand beside the unchanged ones
    assert sorted(needs(js["docker-publish"])) == sorted([*GATES, "docker", "reuse"])
    assert needs(js["pin-dev"]) == ["docker-publish"] and needs(js["release-image"]) == ["main-ci"]
    tags = next(s for s in uses(js["docker-publish"], "docker/metadata-action"))["with"]["tags"]
    assert "type=sha,prefix=sha-,format=long" in tags and "type=sha,prefix=sha-,format=short" in tags and "latest" in tags


@pytest.mark.parametrize("template", IMAGE)
def test_the_release_gates_read_a_reused_run_unchanged_ac_255_6(tmp_path, monkeypatch, template):  # AC-255.6
    import subprocess

    import comprelease
    import ship
    js = jobs(template)
    names = []                                       # the job names a reused main run shows, as the template computes them
    for gate in GATES:
        names.append(evaluate(js[gate]["name"], ctx("push", ref="refs/heads/main", reuse="true", pr="12", run="123")))
    for arch in ("amd64", "arm64"):
        names.append(evaluate(js["docker"]["name"], ctx("push", ref="refs/heads/main", reuse="true", pr="12", run="123", arch=arch)))
    assert [n.split(" ")[0] for n in names if not n.startswith("docker")] == list(GATES), names     # the fixed names
    assert [n for n in names if n.startswith("docker")] == ["docker (amd64, reused from PR #12 run 123)",
                                                            "docker (arm64, reused from PR #12 run 123)"]
    doc = {"jobs": [{"name": n, "conclusion": "success"} for n in [*names, "publish-reused (publish the PR's image and pin dev)"]]
           + [{"name": n, "conclusion": "skipped"} for n in ("docker (publish multi-arch manifest)", "pin-dev (ask the system repo to pin dev to this build)")]}
    rc, out, _ = run_main_ci(tmp_path, template, [[_run(7)]], doc)                  # the tag job's check of main's run
    assert rc == 0, out
    # the release's gate reuse (comprelease.gates) on a commit with a Dockerfile: every gate and docker job is found by its name
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    (repo / "Dockerfile").write_text("FROM scratch\n")
    for args in (["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    view = {"databaseId": 7, "attempt": 1, "conclusion": "success", "updatedAt": now, "url": "https://github.example/o/r/actions/runs/7",
            "jobs": doc["jobs"]}
    listing = [{"databaseId": 7, "status": "completed", "conclusion": "success", "attempt": 1, "updatedAt": now, "url": view["url"]}]
    monkeypatch.setattr(ship, "service_slug", lambda r: "o/r")
    monkeypatch.setattr(comprelease, "_gh_json", lambda r, args: listing if args[:2] == ["run", "list"] else view)
    code, decision = comprelease.gates(repo, sha, 5, 0)
    assert code == 0 and decision["reuse"] is True, decision
    assert all(n in decision["line"] for n in names if n.split(" ")[0] in (*comprelease.GATES, "docker"))


def _reused_world(tmp_path, monkeypatch):
    import json as _json

    import ship
    from gates236_support import ReleaseWorld, report
    w = ReleaseWorld(tmp_path, monkeypatch)

    def done(name, i):
        return {"databaseId": i, "name": name, "status": "completed", "conclusion": "success"}

    w.jobs = [done(f"{g} (reused from PR #12 run 123)", i) for i, g in enumerate(GATES, 1)]
    w.jobs += [done("docker (amd64, reused from PR #12 run 123)", 11), done("docker (arm64, reused from PR #12 run 123)", 12),
               done("image-scan (amd64, reused image)", 13), done("image-scan (arm64, reused image)", 14),
               done("publish-reused (publish the PR's image and pin dev)", 15),
               {**done("docker (publish multi-arch manifest)", 16), "conclusion": "skipped"}]
    w.artifacts = [{"name": "image-scan-amd64", "expired": False}, {"name": "image-scan-arm64", "expired": False}]
    w.reports = {"image-scan-amd64": report(), "image-scan-arm64": report()}
    polls = {"n": 0}
    inner = w._gh

    def gh(args, *, cwd=None, check=True):                         # the run poll: still running on the first read
        if args[:2] == ["run", "list"]:
            polls["n"] += 1
            if polls["n"] == 1:
                ship.GH_ERRORS["run list"] = ""
                return _json.dumps([{"databaseId": 42, "status": "in_progress", "conclusion": None}])
        return inner(args, cwd=cwd, check=check)

    monkeypatch.setattr(ship, "gh", gh)
    return w, polls


def test_wait_commit_accepts_a_reused_run_through_its_scan_artifacts_ac_255_6(tmp_path, monkeypatch, capsys):  # AC-255.6
    w, polls = _reused_world(tmp_path, monkeypatch)
    rc, out = w.wait(capsys)
    assert polls["n"] >= 2                                                         # it polled until the run completed
    assert rc == 0 and out.splitlines()[1].startswith("GREEN:"), out
    downloads = sorted(c[c.index("-n") + 1] for c in w.calls if c[:2] == ["run", "download"])
    assert downloads == ["image-scan-amd64", "image-scan-arm64"]                  # the scan results of the reused docker legs


def test_wait_commit_refuses_a_reused_run_whose_scan_artifact_has_a_blocking_finding_ac_255_6(tmp_path, monkeypatch, capsys):  # AC-255.6
    from gates236_support import report
    w, _ = _reused_world(tmp_path, monkeypatch)
    w.reports["image-scan-arm64"] = report(("CVE-2026-424242", "CRITICAL", "9"))
    rc, out = w.wait(capsys)
    assert rc == 1 and any(ln.startswith("RED:") and "CVE-2026-424242" in ln for ln in out.splitlines()), out


# ---------------- AC-255.7: the critical path (the 60 s are measured in a journey) ----------------

@pytest.mark.parametrize("template", IMAGE)
def test_the_reused_critical_path_is_two_jobs_ac_255_7(template):  # AC-255.7
    js = jobs(template)

    def depth(name: str) -> int:
        return 1 + max((depth(n) for n in needs(js[name])), default=0)

    assert depth("publish-reused") == 2                                            # reuse, publish-reused
    reuse = js["reuse"]
    assert len(steps_of(reuse)) <= 4 and not uses(reuse, "astral-sh/setup-uv") and not uses(reuse, "jetify-com/devbox-install-action")
    assert next(s for s in steps_of(reuse) if s.get("id") == "decide")["timeout-minutes"] == 1


# ---------------- AC-255.13: one job publishes and dispatches ----------------

def _publish(tmp_path, template: str, digests: str, *, docker_rc: int = 0):
    """Runs the manifest step of `publish-reused` with a fake docker; returns the result and the docker calls."""
    import os
    import subprocess

    from waiting import with_prelude
    step = next(s for s in steps_of(jobs(template)["publish-reused"]) if s.get("name", "").startswith("Create the multi-arch manifest"))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    (bin_dir / "docker").write_text(with_prelude(f'#!/usr/bin/env bash\necho "$@" >> {log}\nexit {docker_rc}\n'))
    (bin_dir / "docker").chmod(0o755)
    r = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True, cwd=tmp_path,
                       env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "Acme/Shop-API",
                            "GITHUB_SHA": "a" * 40, "DIGESTS": digests})
    return r, log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("template", IMAGE)
def test_publish_reused_checks_publishes_then_dispatches_ac_255_13(template):  # AC-255.13
    js = jobs(template)
    job = js["publish-reused"]
    assert needs(job) == ["reuse"] and job["if"] == "needs.reuse.outputs.reuse == 'true'"
    assert job["permissions"] == {"contents": "read", "packages": "write"}
    steps = steps_of(job)
    order = [next(i for i, s in enumerate(steps) if text in f"{s.get('name', '')} {s.get('run', '')}")
             for text in ("scripts/accepted-cves.sh", "imagetools create", "/dispatches")]
    assert order == sorted(order)
    assert not [s for s in steps if s.get("continue-on-error") or "always()" in str(s.get("if")) or "failure()" in str(s.get("if"))]
    dispatch, today = steps[order[2]], steps_of(js["pin-dev"])[-1]
    assert dispatch["run"] == today["run"] and dispatch["env"] == today["env"]      # the same request as a full run's pin-dev
    assert not uses(job, "aquasecurity/trivy-action") and not uses(job, "docker/setup-buildx-action")      # nothing slow before it


@pytest.mark.parametrize("template", IMAGE)
def test_publish_reused_tags_the_recorded_digests_ac_255_13(tmp_path, template):  # AC-255.13
    a, b = "sha256:" + "1" * 64, "sha256:" + "2" * 64
    r, calls = _publish(tmp_path, template, f'{{"amd64": "{a}", "arm64": "{b}"}}')
    image = "ghcr.io/acme/shop-api"
    assert r.returncode == 0, r.stderr
    assert calls == [f"buildx imagetools create -t {image}:sha-{'a' * 40} -t {image}:sha-{'a' * 7} -t {image}:latest {image}@{a} {image}@{b}"]


@pytest.mark.parametrize("digests", ['{"amd64": "sha256:short"}', "{}", "", "not json"])
def test_publish_reused_stops_on_a_bad_record_ac_255_13(tmp_path, digests):  # AC-255.13
    r, calls = _publish(tmp_path, "service-python", digests)
    assert r.returncode != 0 and "::error::" in r.stdout and calls == []


def test_publish_reused_fails_when_the_registry_refuses_ac_255_13(tmp_path):  # AC-255.13
    r, calls = _publish(tmp_path, "service-python", '{"amd64": "sha256:' + "1" * 64 + '"}', docker_rc=1)
    assert r.returncode != 0 and len(calls) == 1


def test_the_release_accepts_a_skipped_publish_only_after_publish_reused_ac_255_13(tmp_path, monkeypatch):  # AC-255.13
    import subprocess
    from datetime import datetime, timezone

    import comprelease
    import ship
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "Dockerfile").write_text("FROM scratch\n")
    for args in (["add", "-A"], ["-c", "commit.gpgsign=false", "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()
    now = datetime.now(timezone.utc).isoformat()
    listing = [{"databaseId": 7, "status": "completed", "conclusion": "success", "attempt": 1, "updatedAt": now, "url": "u"}]

    def decide(publish_reused):
        jobs_ = [{"name": f"{g} (x)", "conclusion": "success"} for g in [*GATES, "docker"]]
        jobs_ += [{"name": "docker (publish multi-arch manifest)", "conclusion": "skipped"},
                  {"name": "publish-reused (publish the PR's image and pin dev)", "conclusion": publish_reused}]
        view = {"databaseId": 7, "attempt": 1, "conclusion": "success", "updatedAt": now, "url": "u", "jobs": jobs_}
        monkeypatch.setattr(ship, "service_slug", lambda r: "o/r")
        monkeypatch.setattr(comprelease, "_gh_json", lambda r, args: listing if args[:2] == ["run", "list"] else view)
        return comprelease.gates(tmp_path, sha, 5, 0)[1]
    assert decide("success")["reuse"] is True
    assert decide("skipped")["reuse"] is False


# ---------------- AC-255.8: the PR builds what main would ----------------

def test_the_go_pr_build_passes_the_value_main_passes_ac_255_8():  # AC-255.8
    docker = jobs("service-go")["docker"]
    builds = uses(docker, "docker/build-push-action")
    assert len(builds) == 2 and all(b["with"]["build-args"] == "VERSION=main" for b in builds)


@pytest.mark.parametrize("template", IMAGE)
def test_no_build_input_depends_on_the_ref_or_the_event_ac_255_8(template):  # AC-255.8
    assert "PUSH_DIGEST" in wf(template)["env"]                                    # the PR build is reused, so its inputs must match main's
    for b in uses(jobs(template)["docker"], "docker/build-push-action"):
        for key in ("build-args", "tags", "labels", "target", "context"):
            val = str(b["with"].get(key, ""))
            assert not re.search(r"github\.(ref|ref_name|head_ref|base_ref|event|event_name|run_id|run_number|sha)\b", val), (key, val)


# ---------------- AC-255.10: /platform:update brings it as an ordinary template update ----------------

@pytest.mark.parametrize("template", IMAGE)
def test_the_script_ships_in_the_template_ac_255_3(template):  # AC-255.3
    assert (TEMPLATES / template / "scripts" / "image-reuse.sh").is_file()


@pytest.mark.parametrize("template", IMAGE)
def test_the_workflow_is_an_ordinary_template_update_ac_255_10(template):  # AC-255.10
    copier =yaml.safe_load((TEMPLATES / template / "copier.yml").read_text())
    for pattern in copier.get("_skip_if_exists", []):
        for f in (".github/workflows/ci.yml", "scripts/image-reuse.sh"):
            assert not fnmatch.fnmatch(f, str(pattern)), (pattern, f)


def test_pr_job_name_returns_the_literal_of_a_reuse_name_ac_255_4():  # AC-255.4
    reuse = "${{ needs.reuse.outputs.reuse == 'true' && format('quality (reused from PR #{0} run {1})', needs.reuse.outputs.pr, needs.reuse.outputs.run) || 'quality (ruff + mypy)' }}"
    assert shapes.pr_job_name(reuse) == "quality (ruff + mypy)"
    assert shapes.pr_job_name("ci-extra") == "ci-extra"
    assert shapes.pr_job_name("docker (${{ matrix.arch }})") == "docker (${{ matrix.arch }})"
    assert shapes.pr_job_name("${{ needs.x.outputs.y && 'a' }}") == "${{ needs.x.outputs.y && 'a' }}"
    assert shapes.pr_job_name(jobs("service-python")["quality"]["name"]) == "quality (ruff + mypy)"


# ---------------- AC-255.11: libraries and gitops-app are unchanged (guard) ----------------

@pytest.mark.parametrize("template", OTHERS)
def test_library_and_gitops_app_workflows_are_unchanged_ac_255_11(template):  # AC-255.11
    path = wf_path(template)
    if not path.is_file():
        pytest.skip("no ci.yml")
    names = set(yaml.safe_load(path.read_text())["jobs"])       # later changes are fine (#1576): only this spec's image steps stay out
    assert not names & {"reuse", "publish-reused", "image-record"}
    assert not re.search(r"image-reuse|needs\.reuse|imagetools|PUSH_DIGEST", path.read_text())
    assert not (TEMPLATES / template / "scripts" / "image-reuse.sh").exists()
