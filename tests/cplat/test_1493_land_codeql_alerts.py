"""#1493: a red CodeQL check lists the PR's open alerts (read by `pr=<n>`, again while GitHub has not caught up), says per alert
whether its rule+path is open on main too, falls back to the check run's annotations, and tells the session to restructure."""
import pytest

import ship
from support_241 import CLEAR_TEXT, PR_URL, SLUG, FakeGh, raw, red_check

RUN_LINK = f"https://github.com/{SLUG}/runs/152384677605"


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    r = tmp_path / "shop-api"
    r.mkdir()
    return r


@pytest.fixture()
def gh(monkeypatch):
    fake = FakeGh()
    slept: list[float] = []
    monkeypatch.setattr(ship, "gh", fake)
    monkeypatch.setattr(ship, "sleep", slept.append)
    fake.slept = slept
    return fake


def summary(repo, link=None):
    check = red_check(link=link) if link else red_check()
    return ship.red_summary(repo, PR_URL, [check], [check])[0]


def alert_lines(lines):
    return [ln for ln in lines if ln.startswith("alert #")]


def test_alerts_are_read_by_pr_number_and_say_whether_main_has_them_too(repo, gh):
    gh.alerts = [raw(58, CLEAR_TEXT, "render.py", 987, text="Logs a secret."), raw(41, CLEAR_TEXT, "cfg.py", 999, text="Logs it.")]
    gh.main_alerts = [raw(41, CLEAR_TEXT, "cfg.py", 12)]
    lines = summary(repo)
    assert alert_lines(lines) == [f"alert #41 {CLEAR_TEXT} high cfg.py:999: Logs it. (open on main too)",
                                  f"alert #58 {CLEAR_TEXT} high render.py:987: Logs a secret."]
    reads = [c[1] for c in gh.calls if "code-scanning/alerts?" in c[1]]
    assert reads[0].startswith(f"repos/{SLUG}/code-scanning/alerts?pr=7&state=open")
    assert any("ref=refs/heads/main" in r for r in reads) and not any("refs/pull" in r for r in reads)


def test_an_empty_pr_read_is_asked_again_until_github_lists_the_alerts(repo, gh):
    gh.alerts = [raw(57, CLEAR_TEXT, "core.py", 253)]
    gh.empty_reads = 2
    lines = summary(repo)
    assert len(alert_lines(lines)) == 1 and "code scanning: check red, but no open alert on the PR" not in lines
    assert len(gh.slept) == 2


def test_the_reads_stop_after_the_last_try_and_the_annotations_name_the_places(repo, gh, monkeypatch):
    import codescan
    real = gh.__call__

    def app(args, *, cwd, check=True):          # the check run is GitHub's code-scanning check
        if args == ["api", f"repos/{SLUG}/check-runs/152384677605"]:
            return '{"app": {"slug": "github-advanced-security"}}'
        return real(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", app)
    gh.annotations = [{"path": "core.py", "start_line": 253, "title": "Clear-text logging of sensitive information",
                       "message": "This expression logs secret as clear text.\nAgain."}]
    lines = summary(repo, RUN_LINK)
    assert len(gh.slept) == codescan.ALERT_TRIES - 1
    assert "annotation core.py:253: Clear-text logging of sensitive information: This expression logs secret as clear text." in lines
    assert any(ln.startswith("restructure brief: ") for ln in lines)


def test_a_main_read_github_refuses_still_lists_the_pr_alerts(repo, gh, monkeypatch):
    import codescan
    gh.alerts = [raw(58, CLEAR_TEXT, "render.py", 987, text="Logs a secret.")]
    real = gh.__call__

    def refuse_main(args, *, cwd, check=True):
        if args[0] == "api" and "ref=refs/heads/" in args[1]:
            ship.GH_ERRORS[" ".join(args[:2])] = "gh: Forbidden (HTTP 403)"
            return ""
        return real(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", refuse_main)
    assert codescan.red_check_alerts(repo, SLUG, 7, "CodeQL")[0].line_text() == \
        f"alert #58 {CLEAR_TEXT} high render.py:987: Logs a secret."


def test_the_restructure_brief_forbids_dismissing_and_asks_for_a_push():
    import codescan_land
    assert "never dismiss" in codescan_land.BRIEF and "push" in codescan_land.BRIEF
