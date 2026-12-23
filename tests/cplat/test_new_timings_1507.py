"""#1507: `component new` and `system new` time each step, so a slow run names its slow step."""
import subprocess
import sys

import pytest
import yaml

import core
import newapp
import newsvc


@pytest.fixture()
def fake_clock(monkeypatch):
    """A clock that moves only when a fake step says how long it took."""
    t = [0.0]
    monkeypatch.setattr(newsvc, "clock", lambda: t[0])
    return t


def _copier(tmp_path, script: str) -> list[str]:
    """A stand-in for copier: a Python script that prints what copier prints, timed by the fake clock through a file."""
    path = tmp_path / "fake_copier.py"
    path.write_text(script)
    return [sys.executable, str(path)]


def test_render_times_the_copier_render_and_each_template_task_apart(tmp_path, monkeypatch):
    """The install steps are timed one by one, named by their command, so a slow `devbox install` shows as itself."""
    newsvc.STEPS.clear()
    ticks = iter([0.0, 1.0, 1.5, 98.5, 99.0])      # start, task 1 line, task 2 line, task 3 line, end
    monkeypatch.setattr(newsvc, "clock", lambda: next(ticks))
    cmd = _copier(tmp_path, "import sys\n"
                            "print('    create  f.txt', file=sys.stderr)\n"
                            "print(' > Running task 1 of 3: git init -q -b main', file=sys.stderr)\n"
                            "print(' > Running task 2 of 3: devbox install', file=sys.stderr)\n"
                            "print('some install output')\n"
                            "print(' > Running task 3 of 3: git add -A', file=sys.stderr)\n")
    newsvc.render(cmd)
    assert [n for n, _ in newsvc.STEPS] == ["copier render", "git init -q -b main", "devbox install", "git add -A"]
    assert dict(newsvc.STEPS)["devbox install"] == 97.0
    assert "devbox install 97 s" in newsvc.timing_line(newsvc.STEPS).split("slowest: ")[1].split(",")[0]


def test_a_failed_render_still_reports_copiers_output(tmp_path):
    newsvc.STEPS.clear()
    cmd = _copier(tmp_path, "import sys\nprint('template broken', file=sys.stderr)\nsys.exit(2)\n")
    with pytest.raises(core.PlatformError, match="exit 2.*template broken"):
        newsvc.render(cmd)
    assert [n for n, _ in newsvc.STEPS] == ["copier render"]


def test_timing_line_names_the_total_and_the_three_slowest_steps():
    steps = [("copier render", 1.2), ("devbox install", 97.4), ("gh repo create", 2.0), ("git push", 4.4), ("protecting main", 0.6)]
    assert newsvc.timing_line(steps) == "took 106 s (slowest: devbox install 97 s, git push 4 s, gh repo create 2 s)"
    assert newsvc.timing_line(steps[:1], total=181) == "took 181 s (slowest: copier render 1 s)"


def test_component_new_reports_each_step_with_its_seconds(tmp_path, monkeypatch, capsys, fake_clock):
    """A real render (tasks skipped) and faked GitHub: the report ends in the timing line, --json lists every step."""
    def fake_run(cmd, **kw):
        if cmd[0] == "gh":
            fake_clock[0] += 30.0 if "protection" in " ".join(cmd) else 1.0
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return real_run(cmd, **kw)

    def slow_push(target):
        fake_clock[0] += 5.0

    real_run = newsvc.run
    monkeypatch.setattr(newsvc, "run", fake_run)
    monkeypatch.setattr(newsvc, "push_main", slow_push)
    monkeypatch.setattr(newsvc.core, "has_gh", lambda: True)
    monkeypatch.setattr(newsvc.systemrepo, "check", lambda slug: None)          # spec 248: every component names its system repo
    monkeypatch.setattr(newsvc.compose, "add_remote", lambda *a, **kw: "https://github.com/acme/shop/pull/1")
    monkeypatch.setattr(newsvc, "has_org_secret", lambda slug: True)
    assert newsvc.main(["timed-svc", "d", "--skip-tasks", "--dir", str(tmp_path), "--org", "acme", "--system", "acme/shop", "--json"]) == 0
    out = __import__("json").loads(capsys.readouterr().out)
    steps = {t["step"]: t["seconds"] for t in out["timings"]}
    assert {"copier render", "bootstrap commit", "gh repo create", "git push", "protecting main"} <= set(steps)
    assert steps["protecting main"] == 30.0 and steps["git push"] == 5.0
    assert out["did"][-1].startswith("took ") and "slowest: protecting main 30 s, git push 5 s" in out["did"][-1]


def test_system_new_adds_one_line_over_every_repo_and_the_compose_step(tmp_path, monkeypatch, capsys, fake_clock):
    manifest = tmp_path / "system.yml"
    manifest.write_text(yaml.safe_dump({"system": "shop", "owner": "acme",
                                        "components": [{"name": "shop-api", "description": "API", "type": "service", "lang": "python"}]}))

    def execute(req):
        fake_clock[0] += 100.0 if req["shape"] == "system" else 40.0
        r = core.Report(title="x")
        r.did.append(f"created {req['name']}")
        r.data = {"timings": [{"step": "devbox install", "seconds": 97.0 if req["shape"] == "system" else 35.0}]}
        return r

    def compose_main(argv):
        fake_clock[0] += 12.0
        print("opened https://github.com/acme/shop-gitops/pull/2")
        return 0

    monkeypatch.setattr(newapp.newsvc, "execute", execute)
    monkeypatch.setattr(newapp.compose, "main", compose_main)
    monkeypatch.setattr(newapp.core, "has_gh", lambda: True)
    monkeypatch.setattr(newapp, "_remote_exists", lambda slug: False)
    monkeypatch.setattr(newapp.clusterops, "cluster_repos", lambda org: [])
    monkeypatch.setattr(newapp.clusterops, "needs", lambda app_dir: {})
    monkeypatch.setattr(newapp.clusterrepo, "create", lambda *a, **k: core.Report(title="x"))
    monkeypatch.setattr(newapp, "_published", lambda slug: False)
    monkeypatch.setattr(newapp.newsvc, "has_org_secret", lambda slug: True)
    assert newapp.main([str(manifest), "--org", "acme", "--dir", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert ("all: took 152 s (slowest: shop-gitops devbox install 97 s, shop-api devbox install 35 s, "
            "shop-gitops compose (component add + PR) 12 s)") in out
