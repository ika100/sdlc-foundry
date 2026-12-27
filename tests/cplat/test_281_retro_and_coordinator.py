"""Spec 281 acceptance tests: a model change is an event in the weekly retro (AC-281.6) and the coordinator can be pinned to a full
model ID (AC-281.7). The retro week is 2026-W43 (Monday 2026-10-19 to Sunday 2026-10-25), the week before is 2026-W42."""
import datetime as dt
import re

import pytest

import core
import headless
import settings
from core import PlatformError
from retro_world import records
from retro_world import build as retro_build
from support281 import NEW, OLD, OPUS_ID, ids
from test_headless import repo  # noqa: F401  (fixture)
from test_headless_model import cfg, model_of, project, user  # noqa: F401  (fixture, helpers)
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures of `world`)
from test_runs_report import rec
from test_runs_usage_bench import benchmark_records, world  # noqa: F401  (fixture, helper)
from usage_support import projects  # noqa: F401  (fixture of `world`)

START = dt.datetime(2026, 10, 19, tzinfo=dt.timezone.utc)
END = dt.datetime(2026, 10, 26, tzinfo=dt.timezone.utc)


def used(run_id, ended, model_ids):
    return rec(run_id, ended, usage={"totals": {}, "model_ids": model_ids})


def with_change():
    """The retro fixture plus: sonnet OLD last week, then NEW first on 2026-10-21 (and again on 2026-10-23)."""
    return [*records(), used("m-old", "2026-10-14T10:00:00Z", ids(OLD)), used("m-new-2", "2026-10-23T10:00:00Z", ids(NEW)),
            used("m-new-1", "2026-10-21T10:00:00Z", ids(NEW)), used("m-old-2", "2026-10-20T10:00:00Z", ids(OLD))]


# ---------------- AC-281.6 ----------------

def test_the_first_run_on_a_new_id_is_one_event_per_family_ac_281_6():  # AC-281.6
    import model_ids
    ev = model_ids.changes(with_change(), START, END)
    assert ev == [{"family": "sonnet", "old": OLD, "new": NEW, "date": "2026-10-21", "run_id": "m-new-1"}]


def test_a_week_without_a_change_has_no_event_ac_281_6():  # AC-281.6
    import model_ids
    same = [used("a", "2026-10-14T10:00:00Z", ids(OLD)), used("b", "2026-10-22T10:00:00Z", ids(OLD))]
    assert model_ids.changes(same, START, END) == []
    assert model_ids.changes([used("c", "2026-10-22T10:00:00Z", ids(NEW))], START, END) == []     # no old ID: no event
    assert model_ids.changes([], START, END) == []


def test_each_family_has_its_own_event_and_records_are_deduped_ac_281_6():  # AC-281.6
    import model_ids
    recs = [used("o-old", "2026-10-14T10:00:00Z", ids(OLD, svc_architect=OPUS_ID)),
            used("o-new", "2026-10-22T10:00:00Z", ids(OLD, svc_architect="claude-opus-4-6")),
            used("o-new", "2026-10-22T10:00:00Z", ids(OLD, svc_architect="claude-opus-4-6"))]
    assert model_ids.changes(recs, START, END) == [
        {"family": "opus", "old": OPUS_ID, "new": "claude-opus-4-6", "date": "2026-10-22", "run_id": "o-new"}]


def test_the_report_lists_the_event_and_renders_the_section_after_agents_ac_281_6():  # AC-281.6
    import retro_report
    rep = retro_build(with_change())
    assert "model_changes" in rep, "the report has no model_changes"
    assert rep["model_changes"] == [{"family": "sonnet", "old": OLD, "new": NEW, "date": "2026-10-21", "run_id": "m-new-1"}]
    line = f"- model change sonnet: {OLD} -> {NEW} on 2026-10-21 (run m-new-1)"
    for text in (retro_report.render_text(rep), retro_report.render_public(rep, "")):
        assert "## Model changes" in text and line in text
        assert text.index("## Agents") < text.index("## Model changes")


def test_a_week_without_a_change_says_none_ac_281_6():  # AC-281.6
    import retro_report
    rep = retro_build()
    assert "model_changes" in rep, "the report has no model_changes"
    assert rep["model_changes"] == []
    section = retro_report.render_text(rep).split("## Model changes")[1]
    assert section.strip().splitlines()[0] == "none"
    assert "model change sonnet" not in retro_report.render_text(rep)


# ---------------- AC-281.7 ----------------

@pytest.mark.parametrize("value", ["sonnet", "opus", "haiku"])
def test_an_alias_is_still_accepted_ac_281_7(repo, cfg, capsys, value):  # AC-281.7 (guard: aliases are accepted today, AC-100.5)
    model, out = model_of(repo, capsys, "--model", value)
    assert model == value and f"coordinator: {value} (flag)" in out


@pytest.mark.parametrize("value", ["claude-sonnet-4-5", "claude-opus-4-5-20251101", "claude-3-5-haiku-20241022"])
def test_a_full_id_is_accepted_ac_281_7(repo, cfg, capsys, value):  # AC-281.7
    model, out = model_of(repo, capsys, "--model", value)
    assert model == value and f"coordinator: {value} (flag)" in out


@pytest.mark.parametrize("where", ["project", "user"])
def test_a_full_id_in_a_settings_file_is_used_ac_281_7(repo, cfg, capsys, where):  # AC-281.7
    if where == "project":
        project(repo, "coordinator_model: claude-sonnet-4-5\n")
    else:
        user(cfg, "coordinator_model: claude-sonnet-4-5\n")
    model, out = model_of(repo, capsys)
    assert model == "claude-sonnet-4-5" and f"({where})" in out


def test_a_full_id_in_the_per_workflow_map_is_used_ac_281_7(repo, cfg, capsys):  # AC-281.7
    project(repo, "coordinator_model:\n  build: claude-opus-4-5\n")
    assert model_of(repo, capsys, prompt="/svc:build 900")[0] == "claude-opus-4-5"
    assert model_of(repo, capsys, prompt="/svc:quick-task x")[0] == "sonnet"


@pytest.mark.parametrize("value", ["gpt-5", "claude-4", "claude-sonet-4", "Opus", "claude-", "claude-sonnet 4"])
def test_any_other_value_is_refused_naming_both_forms_ac_281_7(repo, cfg, monkeypatch, value):  # AC-281.7
    started = []
    monkeypatch.setattr(headless.runlog, "start", lambda *a, **k: started.append(a))
    monkeypatch.setattr(headless, "run_once", lambda *a, **k: started.append(a) or 0)
    with pytest.raises(PlatformError) as e:
        headless.main(["/svc:build 900", "--repo", str(repo), "--model", value])
    msg = str(e.value)
    assert f"unknown coordinator model '{value}'" in msg
    assert "sonnet, opus or haiku" in msg and "claude-<…>" in msg
    assert started == []


def test_settings_refuse_a_bad_value_anywhere_and_keep_a_good_one_unchanged_ac_281_7(tmp_path, monkeypatch):  # AC-281.7
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert settings.coordinator_model(tmp_path, "/svc:build 1", "claude-sonnet-4-5-20250929") == ("claude-sonnet-4-5-20250929", "flag")
    (tmp_path / ".platform-settings.yml").write_text("coordinator_model:\n  ship: claude-turbo\n")
    with pytest.raises(PlatformError, match=re.escape("claude-<…>")):
        settings.coordinator_model(tmp_path, "/svc:build 1", None)


def test_a_benchmark_runs_on_a_full_id_and_records_it_ac_281_7(world, store, monkeypatch):  # AC-281.7
    import runs
    assert runs.main(["benchmark", "quick-task", "--model", "claude-sonnet-4-5"]) == 0
    (r,) = benchmark_records(store)
    assert r["benchmark"]["coordinator_model"] == "claude-sonnet-4-5"
    argv = world.headless_calls[0]
    assert argv[argv.index("--model") + 1] == "claude-sonnet-4-5"


def test_a_benchmark_refuses_another_value_before_anything_starts_ac_281_7(world, store):  # AC-281.7
    import runs
    with pytest.raises(core.PlatformError, match=re.escape("claude-<…>")):
        runs.main(["benchmark", "quick-task", "--model", "gpt-5"])
    assert benchmark_records(store) == [] and world.headless_calls == [] and world.log == []

