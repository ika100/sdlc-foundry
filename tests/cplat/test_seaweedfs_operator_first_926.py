"""#926: the first in-cluster bucket of a system installs the SeaweedFS operator in the same rollout; the bucket's Seaweed object hit
the operator's mutating webhook before it ran and before its CA was patched in (x509), and Argo CD retried for ~14 min.

The bucket's PreSync credentials Job (wave 1, before the Seaweed in the Sync phase) now waits for the operator's webhook when this repo
installs the operator. The rendered plan is checked here, and the program runs against the fake API of credentials_fixtures with a
listening or a closed port on 127.0.0.1."""
import socket
import threading
import time

import pytest

from credentials_fixtures import FakeKube, addon, bucket_plan, cred, plan_of, run_script
from resources_fixtures import ENVS, comp, ok, platform_render_module, system


def bsys() -> dict:
    return system({"files": {"type": "bucket"}}, {"api": comp("api", ["files"])})


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def kube():
    k = FakeKube()
    yield k
    k.close()


def test_the_bucket_plan_has_no_webhook_wait_in_any_environment_926(tmp_path):
    """Spec 247: the cluster repo installs the SeaweedFS operator before a system deploys, so no environment waits for its webhook."""
    g = ok(tmp_path, bsys())
    for env in ENVS:
        assert "webhook" not in plan_of(g, addon(env, "files")), env
        assert cred(g, addon(env, "files"))["credentials-job.yaml"]["spec"]["activeDeadlineSeconds"] == 300, env


def test_a_plan_with_a_webhook_still_gets_room_for_the_wait_926():
    r = platform_render_module("render_926")
    hook = {"host": "h", "port": 443, "seconds": r.WEBHOOK_WAIT_SECONDS, "settle": r.WEBHOOK_SETTLE_SECONDS}
    # the wait and the settle time fit in the credentials Job's deadline with time left to write the Secret (#1004)
    assert r.credentials_deadline({"webhook": hook}) >= r.WEBHOOK_WAIT_SECONDS + r.WEBHOOK_SETTLE_SECONDS + 5 * 2
    # the operator's own install took 8 min in journey 27 (#1004): the wait covers it
    assert r.WEBHOOK_WAIT_SECONDS >= 480
    assert r.credentials_deadline({}) == 300


def test_the_renderer_copies_stay_identical():
    from system_fixtures import ROOT
    a = (ROOT / "templates/system/scripts/render.py").read_text()
    assert a == (ROOT / "templates/cluster-gitops/scripts/system_render.py").read_text()
    assert "def wait_webhook(plan):" in a and "    wait_webhook(plan)\n" in a


def test_a_webhook_that_answers_at_once_costs_no_settle_time(tmp_path, kube):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    try:
        plan = {**bucket_plan(), "webhook": {"host": "127.0.0.1", "port": srv.getsockname()[1], "seconds": 20, "settle": 30}}
        t0 = time.time()
        p = run_script(tmp_path, kube, plan)
        assert p.returncode == 0, p.stdout + p.stderr
        assert time.time() - t0 < 15
        assert "answers" in p.stdout and "waiting" not in p.stdout
        assert "shop-files-app" in kube.secrets, "the Secret is written before the wait"
    finally:
        srv.close()


def test_a_webhook_that_starts_late_is_waited_for_then_settled(tmp_path, kube):
    port = free_port()
    srv = socket.socket()

    def start():
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(8)

    def start_after_the_first_probe():
        # the script writes the Secret, then probes: count the delay from the Secret, not from the test's start, because a
        # loaded machine starts the script late and would find the port already open
        pause = threading.Event()       # never set: `wait` is a timed pause the sleep guard does not count
        deadline = time.time() + 60
        while "shop-files-app" not in kube.secrets and time.time() < deadline:
            pause.wait(0.02)
        pause.wait(0.5)
        start()

    timer = threading.Thread(target=start_after_the_first_probe, daemon=True)     # the script finds the port closed first
    timer.start()
    try:
        plan = {**bucket_plan(), "webhook": {"host": "127.0.0.1", "port": port, "seconds": 30, "settle": 1, "interval": 0.2}}
        p = run_script(tmp_path, kube, plan)
        timer.join()
        assert p.returncode == 0, p.stdout + p.stderr
        assert "waiting for the operator webhook" in p.stdout and "waiting 1 s for its CA" in p.stdout
    finally:
        srv.close()


def test_a_webhook_that_never_answers_lets_the_job_go_on(tmp_path, kube):
    plan = {**bucket_plan(), "webhook": {"host": "127.0.0.1", "port": free_port(), "seconds": 1, "settle": 30, "interval": 0.2}}
    p = run_script(tmp_path, kube, plan)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "still does not answer" in p.stdout and "going on without it" in p.stdout
    assert "shop-files-app" in kube.secrets
