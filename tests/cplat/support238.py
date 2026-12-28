"""Spec 238: shared fakes and helpers of the acceptance tests (not a test module).

The scripts of the `ci` workflow (`scripts/ci-rerun.py`, `ci-shard-plan.py`, `ci-flaky.py`) run as subprocesses, so GitHub is a
fake `gh` executable put in front of the conftest guard on PATH. Its state is a JSON file; `FakeGh.calls()` is what the script asked.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
CPLAT = SCRIPTS / "cplat"
TESTS = ROOT / "tests" / "cplat"
REPO = "ika100/sdlc-foundry"
SHA = "abc1234def5678abc1234def5678abc1234def56"
RUN_URL = "https://github.com/ika100/sdlc-foundry/actions/runs/777"
NO_DURATIONS = "no recorded durations: round-robin split"
NO_QUARANTINE = "quarantine list unavailable: all tests blocking"


def sig(test_id: str) -> str:
    """The signature of AC-238.2, computed here from the contract (sha256 of the id alone), not through the code under test."""
    return "flaky:" + hashlib.sha256(test_id.encode()).hexdigest()[:16]


def issue(number, test_id=None, *, state="open", labels=("triage", "auto-filed", "bug", "flaky"), created="2026-12-01T08:00:00Z",
          closed=None, comments=(), body=None):
    text = body if body is not None else ("## Test\n- test id: `%s`\n\nSignature: %s" % (test_id, sig(test_id)) if test_id else "no signature here")
    return {"number": number, "state": state, "labels": list(labels), "created_at": created, "closed_at": closed, "body": text,
            "title": f"[auto] flaky test: {test_id}" if test_id else "something", "comments": list(comments)}


_FAKE = r'''#!{python}
import json, os, re, sys

args = sys.argv[1:]
path = os.environ["FAKE_GH_STATE"]
st = json.load(open(path))
st.setdefault("calls", []).append(args)


def save():
    json.dump(st, open(path, "w"))


def api_issue(i, repo):
    return {"number": i["number"], "html_url": f"https://github.com/{repo}/issues/{i['number']}", "state": i["state"],
            "labels": [{"name": n} for n in i["labels"]], "created_at": i["created_at"], "closed_at": i["closed_at"],
            "body": i["body"], "title": i["title"]}


def flag(name):
    return args[args.index(name) + 1] if name in args else None


if st.get("fail"):
    save()
    sys.stderr.write(st["fail"] + "\n")
    sys.exit(1)
issues = st.setdefault("issues", [])
cmd = args[0] if args else ""
if cmd == "api":
    target = next((a for a in args[1:] if a.startswith("repos/") or a == "search/issues"), "")
    repo = "/".join(target.split("/")[1:3]) if target.startswith("repos/") else st.get("repo", "ika100/sdlc-foundry")
    if target == "search/issues":
        q = next(a[2:] for a in args if a.startswith("q="))
        if "created:>=" in q:
            print(json.dumps({"total_count": st.get("cap_count", 0), "items": []}))
        else:
            m = re.search(r"Signature: (\S+?)\"", q)
            items = [api_issue(i, repo) for i in issues if m and ("Signature: " + m.group(1)) in i["body"]]
            print(json.dumps({"total_count": len(items), "items": items}))
    elif re.fullmatch(r"repos/[^/]+/[^/]+/issues/\d+/comments.*", target):
        number = int(target.split("/issues/")[1].split("/")[0])
        found = next(i for i in issues if i["number"] == number)
        print(json.dumps([{"body": c} for c in found["comments"]]))
    elif re.match(r"repos/[^/]+/[^/]+/issues\?", target):
        query = dict(p.split("=", 1) for p in target.split("?", 1)[1].split("&"))
        want = [x for x in query.get("labels", "").split(",") if x]
        state = query.get("state", "open")
        out = [api_issue(i, repo) for i in issues if all(w in i["labels"] for w in want) and state in ("all", i["state"])]
        print(json.dumps(out))
    elif "/actions/workflows/ci.yml/runs" in target:
        print(json.dumps({"workflow_runs": st.get("runs", [])}))
    elif re.search(r"/actions/runs/(\d+)/artifacts", target):
        run_id = re.search(r"/actions/runs/(\d+)/artifacts", target).group(1)
        print(json.dumps({"artifacts": st.get("artifacts", {}).get(run_id, [])}))
    else:
        sys.stderr.write("fake gh: unknown api path " + target + "\n")
        save()
        sys.exit(1)
elif cmd == "issue" and args[1] == "create":
    body = sys.stdin.read()
    labels = [args[k + 1] for k, a in enumerate(args) if a == "--label"]
    number = max([i["number"] for i in issues] + [st.get("next", 2000)]) + 1
    repo = flag("-R")
    issues.append({"number": number, "state": "open", "labels": labels, "created_at": "2026-12-07T08:00:00Z", "closed_at": None,
                   "body": body, "title": flag("--title"), "comments": []})
    print(f"https://github.com/{repo}/issues/{number}")
elif cmd == "issue" and args[1] == "comment":
    number = int(args[2])
    found = next(i for i in issues if i["number"] == number)
    found["comments"].append(sys.stdin.read())
    print(f"https://github.com/{flag('-R')}/issues/{number}#issuecomment-1")
elif cmd == "label":
    pass
elif cmd == "run" and args[1] == "download":
    run_id = args[2]
    payload = st.get("downloads", {}).get(run_id)
    if payload is None or payload == "FAIL":
        save()
        sys.stderr.write("fake gh: download failed\n")
        sys.exit(1)
    target = flag("-D")
    os.makedirs(target, exist_ok=True)
    with open(os.path.join(target, "durations.json"), "w") as fh:
        fh.write(payload if isinstance(payload, str) else json.dumps(payload))
else:
    sys.stderr.write("fake gh: unknown command " + " ".join(args) + "\n")
    save()
    sys.exit(1)
save()
'''


class FakeGh:
    def __init__(self, tmp_path: Path, **state):
        self.dir = tmp_path / "fakegh"
        self.dir.mkdir()
        self.state_path = tmp_path / "fakegh-state.json"
        self.state_path.write_text(json.dumps({"issues": [], **state}))
        script = self.dir / "gh"
        script.write_text(with_prelude(_FAKE.replace("{python}", sys.executable)))
        script.chmod(0o755)

    @property
    def state(self) -> dict:
        return json.loads(self.state_path.read_text())

    def calls(self) -> list[list[str]]:
        return self.state.get("calls", [])

    def env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST", "CPLAT_FEEDBACK_REPO",
                                                               "GITHUB_REPOSITORY", "CPLAT_AUTO_ISSUES")}
        env["PATH"] = f"{self.dir}{os.pathsep}{env.get('PATH', '')}"
        env["FAKE_GH_STATE"] = str(self.state_path)
        env["PYTHONPATH"] = os.pathsep.join([str(CPLAT), str(TESTS)])
        return env


def run_script(name: str, *args, env: dict, cwd=None, timeout=120) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)], env=env, cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)


def shard_report(shard, *, collected=(), ran=(), rerun=None, failed=None, **extra) -> dict:
    data = {"shard": shard, "total": 4, "collected": list(collected), "ran": list(ran), "wall_s": 10.0, "slowest": [],
            "split": "duration", "estimate_s": 10.5, "notes": [], "quarantined": [], "quarantine_issues": {},
            "failed": failed or {}, "durations": {}, **extra}
    if rerun is not None:
        data["rerun"] = rerun
    return data


def write_json(path: Path, data) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path
