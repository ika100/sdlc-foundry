"""Spec 256 acceptance tests: `cplat instance rollback <component...> --env <env>` pins a component back to the version its environment
ran before, as one PR, with promotion's gates (AC-256.1 to AC-256.8).

Contract: design.md, section Contract. The world is a gitops-app repo with real git commits of the pin files (the history the command
reads); `rollback.gh`, `registry.gh` and `gitops.open_pr` are replaced, as `test_promote_*` replaces the promote seams. The command is
reached through `cplat.main(["instance", "rollback", ...])`, so a test fails on the missing verb, not on an import in the test."""
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

import cplat
import gitops
import model
import promote
import registry
from changelog_support import changelog_entry
from test_gitops import SHA, commit, composed, gh, gitops_repo, matching_registry, pin  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[2]
PR_URL = "https://github.com/acme/todo-gitops/pull/124"
SET_BY = {"number": 41, "title": "chore(promote): todo-api staging"}
REASON = "Checkout fails since 1.2.0."
RUNS = ("1.0.0", "1.1.0", "1.2.0")


class World:
    """A gitops repo, its fake GitHub, and the PRs the command opens."""

    def __init__(self, repo, monkeypatch, capsys):
        self.repo, self.app, self.mp, self.capsys = repo, repo / "applications/todo", monkeypatch, capsys
        self.registry = {"1.0.0", "1.1.0", "1.2.0", "0.1.0", "0.2.0", "sha-" + SHA, "sha-" + SHA[:7]}
        self.open_prs: list = []          # what `gh pr list --state open --json number,url,files` answers
        self.pulls: dict = {}             # commit sha -> the PRs `gh api repos/<slug>/commits/<sha>/pulls` answers
        self.calls: list = []             # every gh call of the command
        self.opened: list = []            # (branch, title, body, changed files, pins) of each PR the command opened
        monkeypatch.setattr(registry, "gh", lambda args: json.dumps(
            [{"name": "sha256:" + "1" * 64, "metadata": {"container": {"tags": sorted(self.registry)}}}]))
        monkeypatch.setattr(gitops, "open_pr", self._open_pr)

    def _open_pr(self, repo, branch, title, body):
        self.opened.append({"branch": branch, "title": title, "body": body, "files": gitops.rendered_changes(repo)})
        return PR_URL

    def gh(self, args):
        self.calls.append(list(args))
        if args[:2] == ["pr", "list"]:
            return json.dumps(self.open_prs)
        if args[:2] == ["repo", "view"]:
            return json.dumps({"nameWithOwner": "acme/todo-gitops"})
        if args[0] == "api" and (m := re.search(r"commits/([0-9a-f]{40})/pulls", args[1])):
            return json.dumps(self.pulls.get(m.group(1), []))
        return "[]"

    def history(self, env, component, entries):
        """Pin `component` in `env` to each (tag, subject) in turn, one commit each, rendered; returns the commit shas."""
        shas = []
        for tag, subject in entries:
            model.write_pin(self.app, env, component, tag)
            gitops.render(self.repo)
            commit(self.repo, subject)
            shas.append(subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip())
        return shas

    def runs(self, env, component="todo-api", tags=RUNS):
        """The usual history: each of `tags` promoted in turn; the PR that set the newest is #41."""
        shas = self.history(env, component, [(t, f"chore(promote): {component} {env} {t}") for t in tags])
        self.pulls[shas[-1]] = [SET_BY]
        return shas

    def rollback(self, *argv, env=None):
        import rollback  # noqa: PLC0415  (absent until the build: the test fails on that)
        self.mp.setattr(rollback, "gh", self.gh)
        for k, v in (env or {}).items():
            self.mp.setenv(k, v)
        self.capsys.readouterr()  # drop what the fixture's compose and promote printed, so `out` is the command's alone
        try:
            code = cplat.main(["instance", "rollback", *argv, "--repo-dir", str(self.repo)])
        except SystemExit as e:
            code = e.code
        out = self.capsys.readouterr()
        return code, out.out, out.err

    def status(self):
        return subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True).stdout.strip()

    def pin(self, env, component="todo-api"):
        return pin(self.repo, env, component) if component == "todo-api" else model.read_pin(self.app, env, component)

    def untouched(self):
        assert self.status() == "" and not self.opened, "a refused or previewed rollback writes nothing and opens no PR"


@pytest.fixture()
def world(gitops_repo, gh, monkeypatch, capsys):  # noqa: F811
    """todo-api in dev, staging and prod; every environment pinned through RUNS, so that each ran 1.0.0, 1.1.0 and now runs 1.2.0."""
    gh.image_tags["todo-api"] |= {"sha-" + SHA, *RUNS}
    matching_registry(monkeypatch, gh)
    composed(gitops_repo, "todo-api")
    promote.main(["todo-api", "--to", "staging", "--repo-dir", str(gitops_repo)])
    commit(gitops_repo, "promote staging")
    promote.main(["todo-api", "--to", "prod", "--repo-dir", str(gitops_repo)])
    commit(gitops_repo, "promote prod")
    w = World(gitops_repo, monkeypatch, capsys)
    for env in ("dev", "staging", "prod"):
        w.runs(env)
    return w


@pytest.fixture()
def bare(gitops_repo, gh, monkeypatch, capsys):  # noqa: F811
    """todo-api promoted to staging once: its pin has no history."""
    gh.image_tags["todo-api"].add("sha-" + SHA)
    matching_registry(monkeypatch, gh)
    composed(gitops_repo, "todo-api")
    promote.main(["todo-api", "--to", "staging", "--repo-dir", str(gitops_repo)])
    commit(gitops_repo, "promote staging")
    return World(gitops_repo, monkeypatch, capsys)


@pytest.fixture()
def two(gitops_repo, gh, monkeypatch, capsys):  # noqa: F811
    """todo-api (ran 1.0.0, 1.1.0, now 1.2.0) and todo-web (ran 0.1.0, now 0.2.0) in staging."""
    composed(gitops_repo, "todo-api")
    composed(gitops_repo, "todo-web")
    promote.main(["--all", "--to", "staging", "--repo-dir", str(gitops_repo)])
    commit(gitops_repo, "promote staging")
    w = World(gitops_repo, monkeypatch, capsys)
    w.runs("staging")
    w.runs("staging", "todo-web", ("0.1.0", "0.2.0"))
    return w


def errors(err):
    return [ln for ln in err.splitlines() if ln.startswith("ERROR:")]


def set_autonomy(w, env, level):
    f = w.app / "system.yaml"
    doc = yaml.safe_load(f.read_text())
    doc["environments"][env]["autonomy"] = {"level": level, "engine": "https://engine.example"} if level != "observe" else {"level": level}
    f.write_text(yaml.safe_dump(doc, sort_keys=False))
    gitops.render(w.repo)
    commit(w.repo, f"autonomy {env} {level}")


def use_database(w):
    f = w.app / "system.yaml"
    doc = yaml.safe_load(f.read_text())
    doc.setdefault("resources", {})["orders-db"] = {"type": "database"}
    doc["components"]["todo-api"]["uses"] = ["orders-db"]
    f.write_text(yaml.safe_dump(doc, sort_keys=False))
    gitops.render(w.repo)
    commit(w.repo, "todo-api uses orders-db")


# ---------------- AC-256.1: finding the version to go back to ----------------

def test_dry_run_prints_current_previous_and_the_pr_that_set_the_current_version_and_changes_nothing(world):  # AC-256.1
    code, out, err = world.rollback("todo-api", "--env", "staging", "--dry-run")
    assert code == 0, out + err
    assert "todo-api: staging 1.2.0 → 1.1.0 (rollback)" in out
    assert "#41" in out and SET_BY["title"] in out
    world.untouched()
    assert world.pin("staging") == "1.2.0"


def test_dry_run_json_names_current_previous_and_the_setting_pr(world):  # AC-256.1
    code, out, err = world.rollback("todo-api", "--env", "staging", "--dry-run", "--json")
    assert code == 0, out + err
    doc = json.loads(out)
    row = doc["rollbacks"][0]
    assert (doc["environment"], row["component"], row["current"], row["previous"]) == ("staging", "todo-api", "1.2.0", "1.1.0")
    assert row["set_by"]["pr"] == 41 and row["set_by"]["title"] == SET_BY["title"]
    assert row["digest_check"] is None and "pr" not in doc


def test_two_rollbacks_in_a_row_step_back_two_versions_and_never_return_to_the_rolled_back_one(world):  # AC-256.1
    world.history("staging", "todo-api", [("1.1.0", "chore(rollback): todo-api staging 1.2.0 → 1.1.0")])
    code, out, err = world.rollback("todo-api", "--env", "staging", "--dry-run", "--json")
    assert code == 0, out + err
    row = json.loads(out)["rollbacks"][0]
    assert (row["current"], row["previous"]) == ("1.1.0", "1.0.0"), "not 1.2.0, the version the last rollback moved away from"


def test_to_picks_an_older_version_the_environment_ran(world):  # AC-256.1
    code, out, err = world.rollback("todo-api", "--env", "staging", "--to", "1.0.0", "--dry-run", "--json")
    assert code == 0, out + err
    row = json.loads(out)["rollbacks"][0]
    assert (row["current"], row["previous"]) == ("1.2.0", "1.0.0")


def test_to_accepts_a_version_a_rollback_moved_away_from(world):  # AC-256.1
    world.history("staging", "todo-api", [("1.1.0", "chore(rollback): todo-api staging 1.2.0 → 1.1.0")])
    code, out, err = world.rollback("todo-api", "--env", "staging", "--to", "1.2.0", "--dry-run", "--json")
    assert code == 0, out + err
    assert json.loads(out)["rollbacks"][0]["previous"] == "1.2.0"


def test_a_leading_v_in_to_is_the_plain_version_of_the_history(world):  # AC-256.1
    code, out, err = world.rollback("todo-api", "--env", "staging", "--to", "v1.0.0", "--dry-run", "--json")
    assert code == 0, out + err
    assert json.loads(out)["rollbacks"][0]["previous"] == "1.0.0"


# ---------------- AC-256.2: one PR, only the pin ----------------

def test_a_rollback_opens_one_pr_that_changes_only_the_pin_and_its_manifests(world):  # AC-256.2
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 0, out + err
    assert PR_URL in out
    assert len(world.opened) == 1
    pr = world.opened[0]
    assert pr["branch"] == "rollback/todo-api-staging"
    assert pr["title"] == "chore(rollback): todo-api staging 1.2.0 → 1.1.0"
    assert "applications/todo/overlays/staging/todo-api/kustomization.yaml" in pr["files"]
    assert all(f.startswith("applications/todo/overlays/staging/todo-api/") for f in pr["files"]), pr["files"]
    assert world.pin("staging") == "1.1.0" and world.pin("dev") == "1.2.0" and world.pin("prod") == "1.2.0"


def test_the_pr_body_names_the_pr_it_undoes_and_the_reason(world):  # AC-256.2
    assert world.rollback("todo-api", "--env", "staging", "--reason", REASON)[0] == 0
    body = world.opened[0]["body"]
    assert "#41" in body and SET_BY["title"] in body
    assert REASON in body and "`1.1.0`" in body and "`1.2.0`" in body


def test_staging_and_prod_need_a_reason_of_three_words(world):  # AC-256.2
    for argv in (["--env", "staging"], ["--env", "staging", "--reason", "too short"], ["--env", "prod", "--confirm", "prod", "--reason", "oops"]):
        code, out, err = world.rollback("todo-api", *argv)
        assert code == 1, out + err
        assert errors(err) and "--reason needs at least three words" in err
        world.untouched()


def test_a_dev_rollback_needs_no_reason(world):  # AC-256.2
    code, out, err = world.rollback("todo-api", "--env", "dev")
    assert code == 0, out + err
    assert len(world.opened) == 1 and world.pin("dev") == "1.1.0"


def test_several_components_open_one_pr_that_moves_each_to_its_own_previous_version(two):  # AC-256.2
    code, out, err = two.rollback("todo-api", "todo-web", "--env", "staging", "--reason", REASON)
    assert code == 0, out + err
    assert len(two.opened) == 1
    pr = two.opened[0]
    assert pr["title"] == "chore(rollback): todo-api todo-web staging"
    assert (two.pin("staging"), two.pin("staging", "todo-web")) == ("1.1.0", "0.1.0")
    assert "todo-api" in pr["body"] and "todo-web" in pr["body"] and "`0.1.0`" in pr["body"] and "`1.1.0`" in pr["body"]


def test_when_one_of_several_is_refused_nothing_is_written_for_any(two):  # AC-256.2
    two.registry.discard("1.1.0")                     # todo-api's target is gone from the registry: that component is refused
    code, out, err = two.rollback("todo-api", "todo-web", "--env", "staging", "--reason", REASON)
    assert code == 1, out + err
    assert "image ghcr.io/acme/todo-api:1.1.0 is no longer in the registry" in err
    two.untouched()
    assert (two.pin("staging"), two.pin("staging", "todo-web")) == ("1.2.0", "0.2.0")


def test_to_names_the_version_of_one_component_only(two):  # AC-256.2
    code, out, err = two.rollback("todo-api", "todo-web", "--env", "staging", "--to", "0.1.0", "--reason", REASON)
    assert code == 1, out + err
    assert "--to names the version of one component" in err
    two.untouched()


# ---------------- AC-256.3: the prod gate ----------------

def test_prod_without_confirm_stops_after_the_preview_with_exit_1(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "prod", "--reason", REASON)
    assert code == 1, out + err
    assert "ABOUT TO ROLL BACK PRODUCTION: todo-api 1.2.0 → 1.1.0; re-run with --confirm prod" in out + err
    assert "todo-api: prod 1.2.0 → 1.1.0 (rollback)" in out, "the preview comes first"
    world.untouched()


def test_prod_with_confirm_opens_the_pr_and_never_merges_it(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "prod", "--confirm", "prod", "--reason", REASON)
    assert code == 0, out + err
    assert len(world.opened) == 1 and world.opened[0]["branch"] == "rollback/todo-api-prod"
    assert PR_URL in out
    assert not [c for c in world.calls if c[:2] == ["pr", "merge"] or "--auto" in c], world.calls
    assert world.pin("prod") == "1.1.0"


def test_prod_says_the_digest_check_is_not_applied_in_the_output_and_the_pr_body(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "prod", "--confirm", "prod", "--reason", REASON)
    assert code == 0, out + err
    line = re.compile(r"digest check not applied: 1\.1\.0 ran in prod from \d{4}-\d{2}-\d{2} to \d{4}-\d{2}-\d{2}")
    assert line.search(out) and line.search(world.opened[0]["body"])
    assert "Production rollback" in world.opened[0]["body"]


def test_prod_json_carries_the_digest_check_and_the_confirmation_state(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "prod", "--reason", REASON, "--dry-run", "--json")
    assert code == 0, out + err
    doc = json.loads(out)
    assert doc["rollbacks"][0]["digest_check"].startswith("not applied: 1.1.0 ran in prod from ")
    assert doc["confirm_needed"] is True and "pr" not in doc, "a prod preview without --confirm prod needs the confirmation"


def test_a_prod_dry_run_needs_no_reason(world):  # AC-256.2
    code, out, err = world.rollback("todo-api", "--env", "prod", "--dry-run")
    assert code == 0, out + err
    assert "todo-api: prod 1.2.0 → 1.1.0 (rollback)" in out
    world.untouched()


def test_confirm_prod_belongs_to_env_prod(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "staging", "--confirm", "prod", "--reason", REASON)
    assert code == 1, out + err
    assert "--confirm prod belongs to --env prod" in err
    world.untouched()


def test_an_unattended_run_never_rolls_back_prod(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "prod", "--confirm", "prod", "--reason", REASON, env={"CPLAT_HEADLESS": "1"})
    assert code == 1, out + err
    assert "an unattended run never rolls back production" in err
    world.untouched()


def test_an_unattended_run_rolls_back_dev_and_staging_only_where_the_autonomy_level_allows(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON, env={"CPLAT_HEADLESS": "1"})
    assert code == 1, out + err
    assert "autonomy level observe does not let an unattended run roll back (needs act)" in err
    world.untouched()
    set_autonomy(world, "staging", "act")
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON, env={"CPLAT_HEADLESS": "1"})
    assert code == 0, out + err
    assert len(world.opened) == 1


def test_an_unattended_dry_run_is_allowed_at_any_level(world):  # AC-256.3
    code, out, err = world.rollback("todo-api", "--env", "prod", "--dry-run", env={"CPLAT_HEADLESS": "1"})
    assert code == 0, out + err
    world.untouched()


def test_the_slash_command_gates_prod_on_the_persons_yes():  # AC-256.3
    path = ROOT / "plugins/instance/commands/rollback.md"
    assert path.is_file(), "/instance:rollback is missing"
    prompt = path.read_text()
    assert prompt.startswith("---") and re.search(r"^description: .+", prompt, re.M)
    assert "$ARGUMENTS" in prompt
    assert "cplat instance rollback" in prompt and "--confirm prod" in prompt
    assert "**Hard rule:**" in prompt
    assert "cplat system wait" in prompt, "after the merge the command waits for the environment"
    assert "WARNING:" in prompt and "ABOUT TO ROLL BACK PRODUCTION" in prompt, "the warning lines are repeated before the confirmation"
    register = ROOT / "docs/rules/plugins/instance/commands/rollback.yml"
    assert register.is_file(), "the prompt's rules are registered"
    entries = yaml.safe_load(register.read_text())
    entries = entries.get("rules", entries) if isinstance(entries, dict) else entries
    assert any(isinstance(e, dict) and e.get("class") == "hard" and e.get("hard") == "prod-needs-explicit-confirm" for e in entries)


# ---------------- AC-256.4: refusals ----------------

def test_no_instance_in_the_environment_is_refused(gitops_repo, gh, monkeypatch, capsys):  # AC-256.4  # noqa: F811
    composed(gitops_repo, "todo-api")
    w = World(gitops_repo, monkeypatch, capsys)
    code, out, err = w.rollback("todo-api", "--env", "prod", "--reason", REASON)
    assert code == 1, out + err
    assert errors(err) == ["ERROR: todo-api has no instance in prod"]
    w.untouched()


def test_an_environment_that_never_ran_another_version_is_refused(bare):  # AC-256.4
    code, out, err = bare.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 1, out + err
    assert errors(err) == ["ERROR: staging never ran another version of todo-api"]
    bare.untouched()


def test_a_target_image_that_left_the_registry_is_refused_naming_image_and_tag(world):  # AC-256.4
    world.registry.discard("1.1.0")
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 1, out + err
    assert errors(err) == ["ERROR: image ghcr.io/acme/todo-api:1.1.0 is no longer in the registry"]
    world.untouched()


def test_an_open_pr_that_changes_the_pin_is_refused_naming_its_url(world):  # AC-256.4
    url = "https://github.com/acme/todo-gitops/pull/77"
    world.open_prs = [{"number": 77, "url": url, "files": [{"path": "applications/todo/overlays/staging/todo-api/kustomization.yaml"}]}]
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 1, out + err
    assert errors(err) == [f"ERROR: an open pull request changes todo-api's pin in staging: {url}"]
    world.untouched()


def test_an_open_pr_for_another_component_or_environment_does_not_block(world):  # AC-256.4
    world.open_prs = [{"number": 77, "url": "https://x/77", "files": [{"path": "applications/todo/overlays/prod/todo-api/kustomization.yaml"},
                                                                    {"path": "applications/todo/overlays/staging/todo-web/kustomization.yaml"}]}]
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 0, out + err
    assert len(world.opened) == 1


def test_to_a_version_the_environment_never_ran_is_refused(world):  # AC-256.4
    code, out, err = world.rollback("todo-api", "--env", "staging", "--to", "0.9.9", "--reason", REASON)
    assert code == 1, out + err
    assert errors(err) == ["ERROR: --to 0.9.9: staging never ran 0.9.9 of todo-api"]
    world.untouched()


# ---------------- AC-256.5: dev follows main (guard) ----------------

def test_the_dev_form_of_promote_keeps_working(world):  # AC-256.5
    assert promote.main(["todo-api", "--to", "dev", "--version", "1.0.0", "--repo-dir", str(world.repo)]) == 0
    assert world.pin("dev") == "1.0.0"


def test_a_dev_rollback_says_dev_follows_main(world):  # AC-256.2
    code, out, err = world.rollback("todo-api", "--env", "staging", "--dry-run")
    assert code == 0, out + err
    assert "dev follows main" not in out
    code, out, err = world.rollback("todo-api", "--env", "dev", "--dry-run")
    assert code == 0, out + err
    assert "dev follows main: the next merge to main pins dev again" in out
    code, out, err = world.rollback("todo-api", "--env", "dev")
    assert code == 0, out + err
    assert "dev follows main: the next merge to main pins dev again" in out
    assert "dev follows main: the next merge to main pins dev again" in world.opened[0]["body"]


# ---------------- AC-256.6: the database warning ----------------

WARNING = ("WARNING: todo-api uses orders-db: schema changes made since 1.1.0 are not undone; "
           "check that 1.1.0 runs on the current schema")


def test_a_component_with_a_database_gets_the_warning_in_the_preview_and_the_pr(world):  # AC-256.6
    use_database(world)
    code, out, err = world.rollback("todo-api", "--env", "staging", "--dry-run", "--json")
    assert code == 0, out + err
    assert json.loads(out)["warnings"] == [WARNING]
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 0, out + err
    assert WARNING in out and WARNING in world.opened[0]["body"]


def test_a_component_without_a_database_gets_no_warning(world):  # AC-256.6
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 0, out + err
    assert "WARNING:" not in out and "WARNING:" not in world.opened[0]["body"]


def test_the_database_warning_does_not_refuse_the_rollback(world):  # AC-256.6
    use_database(world)
    code, out, err = world.rollback("todo-api", "--env", "staging", "--reason", REASON)
    assert code == 0, out + err
    assert len(world.opened) == 1


# ---------------- AC-256.7: nothing changes for a repo that never rolls back (guard) ----------------

def test_promote_behaves_as_before(bare):  # AC-256.7
    assert promote.main(["todo-api", "--to", "prod", "--version", "v1.2.0", "--repo-dir", str(bare.repo)]) == 0
    assert bare.pin("prod") == "1.2.0"


def test_no_template_carries_the_rollback_command():  # AC-256.7
    hits = [str(p.relative_to(ROOT)) for p in (ROOT / "templates").rglob("*")
            if p.is_file() and p.stat().st_size < 2_000_000 and "instance rollback" in p.read_text(errors="ignore")]
    assert hits == [], "a system repo takes the release without /platform:update: no template file changes"


# ---------------- AC-256.8: docs, plugin, changelog ----------------

def test_the_promotion_command_names_instance_rollback_instead_of_reverting_the_pr():  # AC-256.8
    prompt = (ROOT / "plugins/instance/commands/promote.md").read_text()
    assert "/instance:rollback" in prompt
    assert "revert the merged" not in prompt


def test_the_delivery_guide_describes_the_rollback():  # AC-256.8
    guide = (ROOT / "docs/HOW-IT-WORKS.md").read_text()
    assert "/instance:rollback" in guide
    assert "To roll back, revert it" not in guide
    assert "--confirm prod" in guide and "/resource:restore" in guide
    assert "--to" in guide and "rolled back from" in guide, "the previous-version rule: the history, skipping rolled-back versions, --to"
    assert "schema" in guide, "the database warning"


def test_the_instance_plugin_ships_the_command():  # AC-256.8
    plugin = json.loads((ROOT / "plugins/instance/.claude-plugin/plugin.json").read_text())
    market = next(p for p in json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())["plugins"] if p["name"] == "instance")
    assert (ROOT / "plugins/instance/commands/rollback.md").is_file()
    assert tuple(map(int, plugin["version"].split("."))) >= (1, 9, 0) and market["version"] == plugin["version"]
    assert "/instance:rollback" in (ROOT / "plugins/instance/README.md").read_text()


def test_a_changelog_fragment_lists_the_new_command():  # AC-256.8
    assert changelog_entry("cplat instance rollback", fragment="256-*.added.md")
    assert changelog_entry("/instance:rollback", fragment="256-*.added.md")
