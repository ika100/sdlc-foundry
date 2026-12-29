"""The e2e workflows install the pinned k3d through scripts/install-k3d.sh: retried, and checked by its checksum."""
import os
import re
import subprocess
from pathlib import Path

from waiting import with_prelude

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "install-k3d.sh"


def _run(tmp_path, content: bytes):
    """Runs the installer with a fake curl that writes `content`, on a Linux x86_64 as `uname` says."""
    fake = tmp_path / "bin"
    fake.mkdir()
    (tmp_path / "asset").write_bytes(content)
    (fake / "curl").write_text(with_prelude(f'#!/usr/bin/env bash\necho "$@" > {tmp_path}/args\n'
                                            f'while [ $# -gt 0 ]; do [ "$1" = -o ] && cp {tmp_path}/asset "$2"; shift; done\n'))
    (fake / "uname").write_text('#!/usr/bin/env bash\n[ "$1" = -s ] && echo Linux || echo x86_64\n')
    (fake / "sha256sum").write_text('#!/usr/bin/env bash\nexec shasum -a 256 -c -\n' if os.uname().sysname == "Darwin"
                                    else '#!/usr/bin/env bash\nexec /usr/bin/sha256sum "$@"\n')
    for f in fake.iterdir():
        f.chmod(0o755)
    target = tmp_path / "target"
    target.mkdir()
    r = subprocess.run(["bash", str(SCRIPT), str(target)], capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"})
    return r, target / "k3d", (tmp_path / "args").read_text()


def test_a_download_with_the_wrong_checksum_is_not_installed(tmp_path):
    r, binary, args = _run(tmp_path, b"not k3d")
    assert r.returncode == 1 and "checksum" in r.stderr and not binary.exists()
    assert "--retry 8" in args and "--retry-all-errors" in args and "/v5.8.3/k3d-linux-amd64" in args


def test_every_workflow_installs_k3d_through_the_script():
    used = 0
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text()
        assert "k3d-io/k3d" not in text, wf.name
        used += len(re.findall(r"TAG=v5\.8\.3 bash scripts/install-k3d\.sh", text))
    assert used >= 8
