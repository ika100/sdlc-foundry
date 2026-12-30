"""#1744: `cplat system ship entry apply` relays the lines about missing operators and says what to do with their pull request."""
import subprocess

import appship

LINE = "operator cloudnative-pg (dev): acme/home does not provide it; opened https://github.com/acme/home/pull/2"


def test_entry_apply_names_the_operator_pull_request(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.setattr(appship.state, "require_state", lambda repo: {"spec": "001-x", "repos": {"gitops": {"clone": str(tmp_path)}}})
    monkeypatch.setattr(appship.state, "plan_repos", lambda repo, spec: [
        {"id": "gitops", "gitops": [{"resource": "postgres"}, {"uses": "postgres", "component": "api"}]}])
    real = appship.run

    def run(cmd, **kw):
        if cmd[0] == "git":
            return real(cmd, **kw)
        return subprocess.CompletedProcess(cmd, 0, "changed system.yaml\n" + (LINE + "\n" if "--repo-dir" in cmd else ""), "")
    monkeypatch.setattr(appship, "run", run)
    out = appship.entry_apply(tmp_path, "gitops")
    assert out.count(LINE) == 1
    step = next(ln for ln in out if "cplat pr wait 2 -R acme/home --merge" in ln)
    assert "cplat cluster wait" in step
    assert out.index(LINE) < out.index(step) < out.index("validate: green")


def test_entry_apply_adds_no_cluster_step_without_a_pull_request():
    assert appship.cluster_steps([]) == []
    assert appship.cluster_steps(["operator x (dev): no cluster repo lists acme/shop: register it"]) == []
