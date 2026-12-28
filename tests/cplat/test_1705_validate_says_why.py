"""#1705: devbox runs a recipe with `set -e`; `validate` still prints what kubeconform found, and retries a failed schema download up to four times."""
import json
import subprocess

import pytest

from waiting import with_prelude
from system_fixtures import ROOT

INVALID = "a.yaml - Service a is invalid: additional properties 'portz' not allowed"
DOWNLOAD = "a.yaml - Service a failed validation: failed downloading schema at https://example.invalid/service.json"
OK = "Summary: 1 resource found in 1 file - Valid: 1, Invalid: 0, Errors: 0, Skipped: 0"


@pytest.fixture(params=["system", "cluster-gitops"])
def validate(request, tmp_path):
    recipe = json.loads((ROOT / "templates" / request.param / "devbox.json").read_text())["shell"]["scripts"]["validate"]
    repo, bin_ = tmp_path / "repo", tmp_path / "bin"
    for d in (repo / "scripts", repo / "bootstrap", repo / "applications", bin_):
        d.mkdir(parents=True)
    (repo / "bootstrap" / "a.yaml").write_text("kind: Service\n")
    (repo / "scripts" / "uv-script.sh").write_text('case "$*" in *--trees*) echo "home rendered" ;; esac\n')
    (repo / "scripts" / "check-policies.sh").write_text("exit 0\n")
    (repo / "scripts" / "gate.sh").write_text((ROOT / "templates" / "system" / "scripts" / "gate.sh").read_text())

    def run(*answers):
        """kubeconform gives one answer (exit code, text) per call, the last one again after that."""
        for i, (rc, text) in enumerate(answers, 1):
            (tmp_path / f"answer-{i}").write_text(f"{text}\n")
            (tmp_path / f"rc-{i}").write_text(str(rc))
        for tool, body in (("kustomize", "echo 'kind: Service'"),
                           ("kubeconform", f'cd "{tmp_path}"; n=$(($(cat calls 2>/dev/null || echo 0) + 1)); echo $n > calls; i=$n; '
                                           f'[ $i -le {len(answers)} ] || i={len(answers)}; cat answer-$i; exit "$(cat rc-$i)"')):
            (bin_ / tool).write_text(with_prelude(f"#!/bin/sh\n{body}\n"))
            (bin_ / tool).chmod(0o755)
        p = subprocess.run(["sh", "-c", f"set -e\n{recipe}"], cwd=repo, capture_output=True, text=True,
                           env={"PATH": f"{bin_}:/usr/bin:/bin", "KUBECONFORM_RETRY_S": "0"})
        return p.returncode, p.stdout + p.stderr, int((tmp_path / "calls").read_text())
    return run


def test_an_invalid_manifest_is_named_and_not_tried_again(validate):
    rc, out, calls = validate((1, INVALID))
    assert rc == 1 and INVALID in out and calls == 1, out


def test_a_failed_schema_download_is_tried_once_more(validate):
    rc, out, calls = validate((1, DOWNLOAD), (0, OK))
    assert rc == 0 and OK in out and calls == 2, out


def test_a_download_that_keeps_failing_is_red_and_says_so(validate):
    rc, out, calls = validate((1, DOWNLOAD))
    assert rc == 1 and DOWNLOAD in out and calls == 5, out


def test_a_download_that_fails_three_times_then_works_is_green(validate):
    rc, out, calls = validate((1, DOWNLOAD), (1, DOWNLOAD), (1, DOWNLOAD), (0, OK))
    assert rc == 0 and OK in out and calls == 4, out
