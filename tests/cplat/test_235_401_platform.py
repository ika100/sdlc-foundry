"""Spec 235 acceptance tests, AC-235.8 on the platform side: the alert poll and the retro name the secret GitHub rejected and keep
their exit status. Faked: `alertissues.tracker` (as in spec 092's tests) and the retro's report step."""
import pytest

import core
import support_235 as s
from alerts_fakes import GITOPS
from test_alerts_poll import API, FIRING, Q, World as PollWorld

LINE_ALERTS = ("::error::ALERTS_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set ALERTS_TOKEN "
               f"-R {GITOPS}")
RUNS = "acme/runs"
LINE_RETRO = ("::error::RETRO_GH_TOKEN was rejected by GitHub (expired or invalid): renew it with gh secret set RETRO_GH_TOKEN "
              f"-R {RUNS}")


@pytest.fixture()
def w(tmp_path, monkeypatch, capsys):
    return PollWorld(tmp_path, monkeypatch, capsys)


def in_actions(monkeypatch, repo):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", repo)


# ---------------- the alert poll ----------------

def test_the_alert_poll_names_the_secret_once_when_a_service_repo_rejects_it(w, monkeypatch):  # AC-235.8
    w.app()
    w.net.on(Q, FIRING)
    monkeypatch.setenv("ALERTS_TOKEN", s.VALUES["ALERTS_TOKEN"])
    in_actions(monkeypatch, GITOPS)
    w.tr.raises[API] = "GitHub refused: HTTP 401: Bad credentials"
    code, out = w.poll()
    assert code == 1                                         # a rerouted issue ends the run red, as without the line
    assert out.count(LINE_ALERTS) == 1, out
    assert s.VALUES["ALERTS_TOKEN"] not in out


def test_two_rejecting_service_repos_still_print_the_line_once(w, monkeypatch):  # AC-235.8
    w.app()
    w.net.on(Q, [*FIRING, {"job": "shop-web", "deployment_environment_name": "dev"}])
    monkeypatch.setenv("ALERTS_TOKEN", s.VALUES["ALERTS_TOKEN"])
    in_actions(monkeypatch, GITOPS)
    w.tr.raises[API] = "GitHub refused: HTTP 401: Bad credentials"
    w.tr.raises["acme/shop-web"] = "GitHub refused: HTTP 401: Bad credentials"
    code, out = w.poll()
    assert code == 1
    assert out.count(LINE_ALERTS) == 1, out


def test_the_alert_poll_keeps_its_exit_status_with_and_without_the_line(w, monkeypatch):  # AC-235.8
    w.app()
    w.net.on(Q, FIRING)
    w.tr.raises[API] = "GitHub refused: HTTP 401: Bad credentials"
    plain_code, plain_out = w.poll()                          # not in Actions, no token: no line
    assert "was rejected by GitHub" not in plain_out
    monkeypatch.setenv("ALERTS_TOKEN", s.VALUES["ALERTS_TOKEN"])
    in_actions(monkeypatch, GITOPS)
    code, out = w.poll()
    assert code == plain_code == 1 and LINE_ALERTS in out


def test_the_alert_poll_prints_no_line_for_another_error(w, monkeypatch):  # AC-235.8
    w.app()
    w.net.on(Q, FIRING)
    monkeypatch.setenv("ALERTS_TOKEN", s.VALUES["ALERTS_TOKEN"])
    in_actions(monkeypatch, GITOPS)
    w.tr.raises[API] = "GitHub refused: HTTP 500: server error"
    code, out = w.poll()
    assert code == 1 and "was rejected by GitHub" not in out
    w.tr.raises[API] = "GitHub refused: HTTP 403: Resource not accessible by personal access token"
    code, out = w.poll()
    assert code == 1 and "was rejected by GitHub" not in out
    w.tr.raises[API] = "GitHub refused: HTTP 401: Bad credentials"      # positive control: the 401 does print the line
    code, out = w.poll()
    assert code == 1 and LINE_ALERTS in out


def test_the_alert_poll_prints_no_line_when_the_token_is_not_set(w, monkeypatch):  # AC-235.8
    w.app()
    w.net.on(Q, FIRING)
    in_actions(monkeypatch, GITOPS)
    w.tr.raises[API] = "GitHub refused: HTTP 401: Bad credentials"
    code, out = w.poll()
    assert code == 1 and "was rejected by GitHub" not in out
    monkeypatch.setenv("ALERTS_TOKEN", s.VALUES["ALERTS_TOKEN"])         # positive control: with the token set the line appears
    code, out = w.poll()
    assert code == 1 and LINE_ALERTS in out


def test_a_healthy_poll_prints_no_line(w, monkeypatch):  # AC-235.8
    w.app()
    w.net.on(Q, FIRING)
    monkeypatch.setenv("ALERTS_TOKEN", s.VALUES["ALERTS_TOKEN"])
    in_actions(monkeypatch, GITOPS)
    code, out = w.poll()
    assert code == 0 and "was rejected by GitHub" not in out
    w.tr.raises[API] = "GitHub refused: HTTP 401: Bad credentials"      # positive control: a 401 prints the line
    code, out = w.poll()
    assert code == 1 and LINE_ALERTS in out


# ---------------- the retro ----------------

def failing(monkeypatch, text):
    import retro

    def boom(*a, **k):
        raise core.PlatformError(text)

    monkeypatch.setattr(retro, "build_report", boom)
    monkeypatch.setattr(retro, "_post", boom)
    return retro


@pytest.mark.parametrize("argv", [["--week", "2026-W43"], ["post"]])
def test_the_retro_names_the_secret_on_a_401_and_still_fails(argv, monkeypatch, capsys):  # AC-235.8
    retro = failing(monkeypatch, "platform issues of ika100/sdlc-foundry cannot be read: gh: Bad credentials (HTTP 401)")
    in_actions(monkeypatch, RUNS)
    with pytest.raises(core.PlatformError, match="Bad credentials"):
        retro.main(argv)
    out = capsys.readouterr()
    assert (out.out + out.err).count(LINE_RETRO) == 1


def test_the_retro_prints_no_line_outside_actions(monkeypatch, capsys):  # AC-235.8
    retro = failing(monkeypatch, "gh: Bad credentials (HTTP 401)")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(core.PlatformError):
        retro.main(["--week", "2026-W43"])
    out = capsys.readouterr()
    assert "was rejected by GitHub" not in out.out + out.err
    in_actions(monkeypatch, RUNS)                                        # positive control: inside Actions the 401 prints the line
    with pytest.raises(core.PlatformError):
        retro.main(["--week", "2026-W43"])
    out = capsys.readouterr()
    assert (out.out + out.err).count(LINE_RETRO) == 1


def test_the_retro_prints_no_line_for_another_failure(monkeypatch, capsys):  # AC-235.8
    retro = failing(monkeypatch, "run store acme/runs cannot be read: gh: Not Found (HTTP 404)")
    in_actions(monkeypatch, RUNS)
    with pytest.raises(core.PlatformError, match="404"):
        retro.main(["--week", "2026-W43"])
    out = capsys.readouterr()
    assert "was rejected by GitHub" not in out.out + out.err
    retro = failing(monkeypatch, "gh: Bad credentials (HTTP 401)")       # positive control: a 401 in the same scenario prints the line
    with pytest.raises(core.PlatformError):
        retro.main(["--week", "2026-W43"])
    out = capsys.readouterr()
    assert (out.out + out.err).count(LINE_RETRO) == 1


@pytest.mark.parametrize("text, expected", [
    ("gh: Bad credentials (HTTP 401)", True), ("HTTP 401: Unauthorized", True), ("Bad credentials", True),
    ("gh: Not Found (HTTP 404)", False), ("HTTP 403: rate limit", False), ("HTTP 500", False), ("", False),
])
def test_is_rejection_recognises_a_401_by_its_text(text, expected):  # AC-235.8
    assert s.tokens().is_rejection(text) is expected


def test_the_rejected_line_is_the_contract_text():  # AC-235.8
    assert s.tokens().rejected_line("RETRO_GH_TOKEN", RUNS) in (LINE_RETRO, LINE_RETRO.removeprefix("::error::"))
