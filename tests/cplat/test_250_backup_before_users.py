"""Spec 250 acceptance tests: a database with a backup in an environment has its instance, its backup bucket and the backup chain
there without a running consumer (AC-250.1, AC-250.2 model part, AC-250.3, AC-250.4, AC-250.6).

Contract: docs/specs/250-prod-resources-exist-before-their-users/design.md "Contract". The renderer runs as a script in a
hand-built checkout (resources_fixtures.ok), the model is loaded from the same system.yaml, `cplat resource backup` runs against a
committed checkout (backup_fixtures.make_repo); nothing touches a cluster. The 90 s bound of AC-250.3 is measured in a journey.
Spec 250 replaces spec 139's rule "no database instance without a component" (test_backup_bucket_139.py)."""
import json

import yaml

from autonomy_support import DEV_URL, with_autonomy
from backup_fixtures import bdoc, make_repo
from resources_fixtures import APP, addon_names, comp, ok, platform_render_module, sets, y
from support_226 import model_doc, show
from system_fixtures import PINS, files, mod, render5, write_system
from test_commands_114 import run
from test_settings_commands_187 import DEFAULTS

DEV = {"to": "backups"}
DB_FILES = ["cluster.yaml", "kustomization.yaml", "objectstore.yaml", "scheduledbackup.yaml"]


def no_consumer(dbb=None, envb=None, bucket_kw=None, db_kw=None):
    """orders-db and the bucket `backups`, both used by `api`, which runs in dev and staging only: prod has no consumer."""
    return bdoc(dbb=dbb, envb=envb, bucket_kw=bucket_kw, db_kw=db_kw,
                comps={"api": comp("api", ["orders-db", "backups"], envs=("dev", "staging"))})


def with_consumer(dbb=None):
    return bdoc(dbb=dbb)


def under(g, env, name) -> dict[str, str]:
    base = f"{APP}/addons/{env}/{name}/"
    return {k[len(base):]: v for k, v in g.items() if k.startswith(base)}


# ---------------- AC-250.1: the instance, its bucket and the chain without a running consumer ----------------

def test_a_database_backup_where_no_component_runs_renders_the_database_ac_250_1(tmp_path):  # AC-250.1
    g = ok(tmp_path / "a", no_consumer(dbb={"prod": DEV}))
    used = ok(tmp_path / "b", with_consumer(dbb={"prod": DEV}))
    got = under(g, "prod", "orders-db")
    assert set(DB_FILES) <= set(got), sorted(got)
    assert got == under(used, "prod", "orders-db")                      # exactly what a running consumer gets, byte for byte
    assert "orders-db" in addon_names(g, "prod")


def test_a_database_backup_where_no_component_runs_renders_its_bucket_and_chain_ac_250_1(tmp_path):  # AC-250.1
    g = ok(tmp_path / "a", no_consumer(dbb={"prod": DEV}))
    used = ok(tmp_path / "b", with_consumer(dbb={"prod": DEV}))
    bucket = under(g, "prod", "backups")
    assert bucket and bucket == under(used, "prod", "backups")
    assert "backups" in addon_names(g, "prod")
    assert sets(g)["shop-addons-prod"] == sets(used)["shop-addons-prod"]
    store = y(g, f"{APP}/addons/prod/orders-db/objectstore.yaml")["spec"]["configuration"]
    assert store["s3Credentials"]["accessKeyId"] == {"name": "shop-backups-app", "key": "accessKeyId"}


def test_the_apps_credentials_are_wired_to_no_component_overlay_ac_250_1(tmp_path):  # AC-250.1
    g = ok(tmp_path / "a", no_consumer(dbb={"prod": DEV}))
    assert under(g, "prod", "orders-db"), "the database is rendered, so that its credentials could be wired"
    assert not [k for k in g if k.startswith(f"{APP}/overlays/prod/")], "no component runs in prod: no overlay, no Application"
    wired = [k for k, v in g.items() if "/overlays/" in k and "shop-orders-db-app" in v]
    assert wired == [], wired                                             # dev and staging overlays belong to `api`, which uses it
    for env in ("dev", "staging"):
        assert f"{APP}/overlays/{env}/api/deployment.yaml" in g


def test_an_environment_backup_target_and_a_database_backup_render_together_ac_250_1(tmp_path):  # AC-250.1
    g = ok(tmp_path, no_consumer(dbb={"prod": DEV}, envb={"prod": DEV}))
    assert {"orders-db", "backups"} <= set(addon_names(g, "prod"))
    assert f"{APP}/backup/prod/schedule.yaml" in g


# ---------------- AC-250.2: the model lists the same apps, so `system wait` waits for them ----------------

def test_the_model_lists_the_backup_only_database_and_its_bucket_ac_250_2(tmp_path):  # AC-250.2
    write_system(tmp_path, no_consumer(dbb={"prod": DEV}))
    m = mod("model").load_dir(tmp_path / APP)
    ri = {(r.resource, r.environment): r for r in m.resource_instances}
    assert ("orders-db", "prod") in ri and ("backups", "prod") in ri, sorted(ri)
    db = ri[("orders-db", "prod")]
    assert db.argo_application == "addon-orders-db-prod" and db.secret == "shop-orders-db-app" and db.external is False
    assert db.backup == {"to": "backups", "schedule": "0 3 * * *", "retention": "30d"}
    assert ri[("backups", "prod")].argo_application == "addon-backups-prod"
    assert ("orders-db", "staging") in ri and ("orders-db", "dev") in ri


def test_the_model_and_the_renderer_list_the_same_instances_ac_250_2(tmp_path):  # AC-250.2
    write_system(tmp_path, no_consumer(dbb={"prod": DEV}))
    r = platform_render_module("render_250_model")
    rendered = {(n, e) for n, e, _, _ in r.resource_instances(r.load_system(tmp_path / APP))}
    m = mod("model").load_dir(tmp_path / APP)
    assert {(ri.resource, ri.environment) for ri in m.resource_instances} == rendered
    assert {("orders-db", "prod"), ("backups", "prod")} <= rendered


def test_model_json_lists_the_backup_only_instance_as_model_show_does_ac_250_2(tmp_path, capsys):  # AC-250.2
    doc = with_autonomy(no_consumer(dbb={"prod": DEV}), dev={"level": "act", "engine": DEV_URL})
    p = render5(tmp_path, doc, pins=PINS)
    assert p.returncode == 0, p.stdout + p.stderr
    got = model_doc(tmp_path, "dev")
    assert got == show(tmp_path, capsys)                                  # model.py `build` and render.py `model_document` stay equal
    assert "addon-orders-db-prod" in json.dumps(got)


# ---------------- AC-250.3: the promotion changes nothing under addons/prod/ ----------------

def test_adding_the_component_to_prod_changes_no_addon_file_ac_250_3(tmp_path):  # AC-250.3
    before = ok(tmp_path / "a", no_consumer(dbb={"prod": DEV}))
    after = ok(tmp_path / "b", bdoc(dbb={"prod": DEV}))
    prod = {k: v for k, v in before.items() if "/addons/prod/" in k}
    assert prod, "the backup PR renders the database and its bucket in prod"
    assert {k: v for k, v in after.items() if "/addons/prod/" in k} == prod
    assert sets(after)["shop-addons-prod"] == sets(before)["shop-addons-prod"]
    assert {k for k in after if "/overlays/prod/" in k} > {k for k in before if "/overlays/prod/" in k}


# ---------------- AC-250.4 (guard): --off on a backup-only instance is refused ----------------

OFF_LINE = ("resources.orders-db.instances.prod: orders-db in prod exists only because of its backup (no component that runs in prod "
            "uses it); turning the backup off would leave an unmanaged database (stateful addons are never pruned)")
OFF_HINT = "keep the backup, or first run a component that uses orders-db in prod"


def off(repo, capsys, *args):
    return run("resource", "backup", "orders-db", "--env", "prod", "--off", "--repo-dir", repo, *args, capsys=capsys)


def test_off_on_a_backup_only_instance_is_refused_with_the_line_and_hint_ac_250_4(tmp_path, capsys):  # AC-250.4
    repo = make_repo(tmp_path, no_consumer(dbb={"prod": DEFAULTS}))
    before = files(repo)
    rc, _, err = off(repo, capsys)
    assert rc == 1 and OFF_LINE in err and OFF_HINT in err
    assert files(repo) == before


def test_off_dry_run_on_a_backup_only_instance_is_refused_too_ac_250_4(tmp_path, capsys):  # AC-250.4
    repo = make_repo(tmp_path, no_consumer(dbb={"prod": DEFAULTS}))
    before = files(repo)
    rc, out, err = off(repo, capsys, "--dry-run")
    assert rc == 1 and OFF_LINE in err and OFF_HINT in err
    assert files(repo) == before


def test_off_with_a_running_consumer_works_as_before_ac_250_4(tmp_path, capsys):  # AC-250.4
    repo = make_repo(tmp_path, bdoc(dbb={"prod": DEFAULTS}))
    rc, out, err = off(repo, capsys)
    assert rc == 0, err
    inst = yaml.safe_load((repo / APP / "system.yaml").read_text())["resources"]["orders-db"].get("instances", {})
    assert "backup" not in (inst.get("prod") or {})


# ---------------- AC-250.6 (guard): no backup and no consumer renders nothing ----------------

def test_a_database_without_backup_and_consumer_renders_nothing_ac_250_6(tmp_path):  # AC-250.6
    g = ok(tmp_path, no_consumer())
    assert under(g, "prod", "orders-db") == {} and under(g, "prod", "backups") == {}
    assert "orders-db" not in addon_names(g, "prod") and "backups" not in addon_names(g, "prod")


def test_a_backup_in_another_environment_does_not_create_the_instance_here_ac_250_6(tmp_path):  # AC-250.6
    g = ok(tmp_path, no_consumer(dbb={"staging": DEV}))
    assert under(g, "prod", "orders-db") == {} and "orders-db" not in addon_names(g, "prod")
    assert "orders-db" in addon_names(g, "staging")


def test_the_model_has_no_instance_for_a_database_without_backup_and_consumer_ac_250_6(tmp_path):  # AC-250.6
    write_system(tmp_path, no_consumer())
    m = mod("model").load_dir(tmp_path / APP)
    assert ("orders-db", "prod") not in {(r.resource, r.environment) for r in m.resource_instances}
