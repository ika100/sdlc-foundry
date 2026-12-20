"""`system set --env ENV`: change one environment's promote rule, policy, host, operators or observability UI in system.yaml and render the manifests."""
from __future__ import annotations

import argparse
import string
from pathlib import Path

from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

import alertnotify
import gitops
import localport
import model
from core import PlatformError, Report, gh_repo, origin_remote

POLICIES = ("audit", "enforce", "off")
STAGING_PROMOTE = ("after-dev-smoke", "manual")
OBSERVABILITY = ("lgtm", "none", "off")   # off removes the observability block
OPERATORS = ("owner", "install")   # owner: the cluster repo installs them (the key is set); install: the system does (no key)
PLACEHOLDERS = ("component", "system", "env")
TREES = ("applications", "bootstrap")


KEYS = ("promote", "policy", "host", "operators", "observability", "notify")


class _Env(argparse.Action):
    """`--env ENV` opens a group; the key flags that follow belong to it."""
    def __call__(self, parser, ns, values, option_string=None):
        ns.groups.append({"env": values, "keys": {}})


class _Key(argparse.Action):
    """A key flag writes into the newest group, or into `before` when no `--env` came yet."""
    def __call__(self, parser, ns, values, option_string=None):
        (ns.groups[-1]["keys"] if ns.groups else ns.before)[self.dest] = values


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cplat system set", description=__doc__)
    p.add_argument("--env", required=True, action=_Env, metavar="ENV", help="the environment to change; repeat --env for several, each takes the keys after it")
    p.add_argument("--promote", action=_Key, metavar="RULE", help="staging: after-dev-smoke|manual; prod: manual")
    p.add_argument("--policy", action=_Key, metavar="POLICY", help="audit|enforce|off")
    p.add_argument("--host", action=_Key, metavar="HOST", help="host template with {component}, {system}, {env}")
    p.add_argument("--operators", action=_Key, metavar="WHO", help="owner (a cluster repo installs the operators) | install (the system does)")
    p.add_argument("--observability", action=_Key, metavar="VALUE", help="lgtm|none (sets observability.ui) | off (removes the observability block)")
    p.add_argument("--notify", action=_Key, metavar="TARGET", help="<to>=<SECRET>[,severity=<s>][,address=<a>] adds an alert target (set the secret with gh secret set) | off (removes every target)")
    p.add_argument("--system", help="system name when the repo has several")
    p.add_argument("--repo-dir", default=".", help="the gitops-app repo (default: current directory)")
    p.add_argument("--pr", action="store_true", help="create branch, commit, push and open a pull request")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    return p


def check_promote(env: str, value: str) -> None:
    key = f"environments.{env}.promote"
    if env == "dev":
        raise PlatformError(f"{key}: dev takes no promote rule", hint="dev follows main; only staging and prod take promote")
    if env == "prod" and value != "manual":
        raise PlatformError(f"{key}: prod takes only manual (got '{value}')", hint="allowed: manual")
    if env != "prod" and value not in STAGING_PROMOTE:
        raise PlatformError(f"{key}: '{value}' is not a promote rule", hint="allowed: " + ", ".join(STAGING_PROMOTE))


def check_policy(env: str, value: str) -> None:
    if value not in POLICIES:
        raise PlatformError(f"environments.{env}.policy: '{value}' is not a policy", hint="allowed: " + ", ".join(POLICIES))


def check_operators(env: str, value: str) -> None:
    if value not in OPERATORS:
        raise PlatformError(f"environments.{env}.operators: '{value}' is not allowed", hint="allowed: " + ", ".join(OPERATORS))


def check_observability(env: str, value: str, block) -> None:
    key = f"environments.{env}.observability"
    block = block or {}
    if value not in OBSERVABILITY:
        raise PlatformError(f"{key}.ui: '{value}' is not allowed", hint="allowed: " + ", ".join(OBSERVABILITY))
    if value == "lgtm" and block.get("exportTo"):
        raise PlatformError(f"{key}.exportTo: ui lgtm and exportTo exclude each other (exportTo is {block['exportTo']})",
                            hint="remove exportTo from system.yaml first, or keep it with --observability none")
    others = [str(k) for k in block if k != "ui"]
    if value == "off" and others:
        raise PlatformError(f"{key}: off would remove {', '.join(others)}", hint="--observability none (keeps the collector without a UI)")


def parse_notify(env: str, value: str) -> dict | None:
    """`off` -> None; `<to>=<SECRET>[,severity=<s>][,address=<a>]` -> the target mapping."""
    if value == "off":
        return None
    first, *rest = value.split(",")
    to, eq, secret = first.partition("=")
    pairs = [r.partition("=") for r in rest]
    if not eq or not to or any(not sep or not k for k, sep, _ in pairs):
        raise PlatformError(f"environments.{env}.observability.notify: '{value}' is not <to>=<SECRET>[,severity=<s>][,address=<a>]")
    item = {"to": to, "secret": secret}
    item.update({k: v for k, _, v in pairs})
    return item


def check_notify(env: str, value: str, conf) -> None:
    """Refuse a value that would leave the environment's notify list broken (the shared `alertnotify` lines)."""
    item = parse_notify(env, value)
    if item is None:
        return
    obs = (conf or {}).get("observability")
    if obs is None:
        raise PlatformError(f"environments.{env}.observability: notify needs observability (set --observability lgtm or none first)")
    targets = [dict(t) for t in obs.get("notify") or [] if isinstance(t, dict)]
    same = [i for i, t in enumerate(targets) if (t.get("to"), t.get("secret")) == (item["to"], item["secret"])]
    if same:
        targets[same[0]] = item
    else:
        targets.append(item)
    try:
        alertnotify.check_targets(env, {**obs, "notify": targets})
    except ValueError as e:
        raise PlatformError(str(e)) from e


def notify_item(item: dict) -> CommentedMap:
    m = CommentedMap(item)
    m.fa.set_flow_style()
    return m


def check_host(env: str, value: str) -> None:
    key = f"environments.{env}.host"
    if not value.strip():
        raise PlatformError(f"{key}: the host must not be empty")
    try:
        fields = [f for _, f, _, _ in string.Formatter().parse(value) if f is not None]
    except ValueError as e:
        raise PlatformError(f"{key}: malformed host template ({e})", hint="placeholders: " + ", ".join("{" + n + "}" for n in PLACEHOLDERS)) from e
    bad = sorted({f for f in fields if f not in PLACEHOLDERS})
    if bad:
        raise PlatformError(f"{key}: unknown placeholder {', '.join('{' + b + '}' for b in bad)}", hint="allowed: " + ", ".join("{" + n + "}" for n in PLACEHOLDERS))


def add_key(conf, key: str, value) -> None:
    """Set `key` in an environment's mapping. A new key goes inside the block, before the comment lines that follow the block's
    last key (ruamel keeps those on that key, so a plain append landed below them, under the next section's comment; #429)."""
    if key in conf or not conf:
        conf[key] = value
        return
    last = list(conf)[-1]
    tail = conf.ca.items.get(last) if hasattr(conf, "ca") else None
    conf[key] = value
    if tail and len(tail) > 2 and tail[2] is not None:
        conf.ca.items[key] = [None, None, tail[2], None]
        tail[2] = None


def add_nested_key(conf, key: str, child: str, value) -> None:
    """Set `conf[key][child]`. When `key:` is empty but holds comment lines (ruamel keeps them on `key`, above anything added),
    the comments move below the new child, so none sits above a key it does not describe (#960)."""
    block = conf.get(key)
    own = conf.ca.items.get(key) if hasattr(conf, "ca") else None
    tail = own[2] if block is None and own and len(own) > 2 else None
    if block is None:
        add_key(conf, key, CommentedMap())
        block = conf[key]
        if tail is not None:
            own[2] = None
    add_key(block, child, value)
    if tail is not None:
        block.ca.items[child] = [None, None, tail, None]


def snapshot(repo: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for t in TREES for p in sorted((repo / t).rglob("*")) if p.is_file()}


def restore(repo: Path, before: dict[Path, bytes]) -> None:
    for t in TREES:
        for p in sorted((repo / t).rglob("*")) if (repo / t).is_dir() else []:
            if p.is_file() and p not in before:
                p.unlink()
    for p, raw in before.items():
        if not p.is_file() or p.read_bytes() != raw:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(raw)


def parse(argv: list[str]) -> tuple[argparse.Namespace, list[dict]]:
    ns = build_parser().parse_args(argv, argparse.Namespace(groups=[], before={}))
    groups, before = ns.groups, ns.before
    if len(groups) == 1:
        groups[0]["keys"] = {**before, **groups[0]["keys"]}     # one group: a key may come before its --env, as before spec 251
    elif before:
        raise PlatformError(f"--{next(iter(before))} comes before the first --env", hint="put each key after the --env it is for")
    return ns, groups


def check_group(g: dict, envs: dict, seen: list[str], system: str, several: bool) -> None:
    env, keys = g["env"], g["keys"]
    if env in seen:
        raise PlatformError(f"environments.{env}: given twice", hint="give each environment one --env group")
    if env not in envs:
        raise PlatformError(f"no environment '{env}' in {system}", hint="environments: " + ", ".join(envs))
    if not keys:
        if several:
            raise PlatformError(f"environments.{env}: nothing to change", hint=f"pass at least one of --promote, --policy, --host, --operators, --observability, --notify after --env {env}")
        raise PlatformError("nothing to change", hint="pass at least one of --promote, --policy, --host, --operators, --observability, --notify")
    if "promote" in keys:
        check_promote(env, keys["promote"])
    if "policy" in keys:
        check_policy(env, keys["policy"])
    if "host" in keys:
        check_host(env, keys["host"])
    if "operators" in keys:
        check_operators(env, keys["operators"])
    if "observability" in keys:
        check_observability(env, keys["observability"], (envs[env] or {}).get("observability"))
    if "notify" in keys:
        conf = dict(envs[env] or {})
        if keys.get("observability") in ("lgtm", "none") and conf.get("observability") is None:
            conf["observability"] = {"ui": keys["observability"]}    # set in the same group
        check_notify(env, keys["notify"], conf)


def plan_group(g: dict, envs: dict, system: str, several: bool) -> None:
    """Fill the group's wanted keys (flag order with several groups, today's fixed order with one), its no-op line,
    its `will_do` lines and its Grafana facts."""
    env, given = g["env"], g["keys"]
    wanted = {k: given[k] for k in (list(given) if several else [k for k in KEYS if k in given])}
    g["noop"] = None
    if wanted.get("observability") == "off" and "observability" not in (envs[env] or {}):
        g["noop"] = f"environments.{env}.observability is not set; nothing to remove"
        del wanted["observability"]
    notify = wanted.get("notify")
    if notify == "off" and not ((envs[env] or {}).get("observability") or {}).get("notify"):
        g["noop"] = (g["noop"] + "; " if g["noop"] else "") + f"environments.{env}.observability.notify is not set; nothing to remove"
        del wanted["notify"]
    g["wanted"] = wanted
    g["obs"] = given.get("observability")
    g["host"] = given.get("host") or (envs[env] or {}).get("host")
    g["grafana"] = {"grafana_url": model.grafana_url(g["host"], system) if g["obs"] == "lgtm" else None} if g["obs"] is not None else {}
    item = parse_notify(env, notify) if "notify" in wanted else None
    g["secret"] = item["secret"] if item else None
    if "notify" in given:
        g["grafana"] = {**g["grafana"], "notify_secret": g["secret"]}    # the JSON facts of the group
    g["lines"] = [f"remove environments.{env}.operators (the system installs its operators)" if (k, v) == ("operators", "install")
                  else f"remove environments.{env}.observability.notify" if (k, v) == ("notify", "off")
                  else f"add notify {item['to']} to environments.{env}.observability (secret {item['secret']}, severity {item.get('severity', 'warning')})" if k == "notify" and item
                  else f"remove environments.{env}.observability" if (k, v) == ("observability", "off")
                  else f"set environments.{env}.observability.ui to {v}" if k == "observability"
                  else f"set environments.{env}.{k} to {v}" for k, v in wanted.items()]


def apply_group(envs: dict, g: dict) -> None:
    env = g["env"]
    conf = envs[env]
    if conf is None:
        envs[env] = conf = {}
    for k, v in g["wanted"].items():
        if (k, v) == ("operators", "install"):
            conf.pop("operators", None)
            continue
        if k == "observability":
            if v == "off":
                conf.pop("observability", None)
                continue
            add_nested_key(conf, "observability", "ui", v)
            continue
        if k == "notify":
            block = conf.get("observability")
            if v == "off":
                if block is not None:
                    block.pop("notify", None)
                continue
            item = notify_item(parse_notify(env, v) or {})
            seq = block.get("notify") if block is not None else None
            if seq is None:
                seq = CommentedSeq()
                add_nested_key(conf, "observability", "notify", seq)
            same = [i for i, t in enumerate(seq) if (t.get("to"), t.get("secret")) == (item["to"], item["secret"])]
            if same:
                seq[same[0]] = item
            else:
                seq.append(item)
            continue
        add_key(conf, k, DoubleQuotedScalarString(v) if k == "policy" and v == "off" else v)    # a bare off is false in YAML 1.1


def wait_hint(app_dir: Path, changed: list[str], system: str | None) -> tuple[str | None, list[str]]:
    """The one `cplat system wait` for the changed environments that run an app, and the environments that run none."""
    import envwait
    m = model.load_dir(app_dir)
    runs = [e for e in changed if envwait.runs_apps(m, e)]
    cmd = "cplat system wait " + " ".join(f"--env {e}" for e in runs) + " --refresh" + (f" --system {system}" if system else "") if runs else None
    return cmd, [e for e in changed if e not in runs]


def pr_title(changed: list[dict]) -> str:
    title = "chore(system): set " + ", ".join(f"{g['env']} {' '.join(g['wanted'])}" for g in changed)
    if len(title) > 72:
        title = "chore(system): set " + ", ".join(g["env"] for g in changed)
    if len(title) > 72:
        title = f"chore(system): set {len(changed)} environments"
    return title


def main(argv: list[str]) -> int:
    ns, groups = parse(argv)
    several = len(groups) > 1
    repo = Path(ns.repo_dir).resolve()
    gitops.say_sync(repo, pr=ns.pr and not ns.dry_run)
    app_dir = gitops.find_app(repo, ns.system)
    localport.use_repo(repo)
    y, data = gitops.load(app_dir)
    envs = data.get("environments") or {}
    for i, g in enumerate(groups):
        check_group(g, envs, [h["env"] for h in groups[:i]], app_dir.name, several)
    for g in groups:
        plan_group(g, envs, app_dir.name, several)
    changed_groups = [g for g in groups if g["wanted"]]
    first = groups[0]

    def emit(r: Report, dry_run: bool) -> None:
        r.emit(dry_run, ns.json)
        if not ns.json:
            for g in groups:
                if g["obs"] == "lgtm":
                    print(f"\nGrafana{' (' + g['env'] + ')' if several else ''}: {model.grafana_location(g['host'], app_dir.name)}")

    per_env = {"environments": {g["env"]: {"keys": list(g["wanted"]), **g["grafana"]} for g in groups}}
    extra = per_env if several else first["grafana"]
    title = f"system set: {', '.join(g['env'] for g in groups)} ({app_dir.name})"
    if not changed_groups:
        r = Report(title=title)
        r.did.append(first["noop"] if not several and first["noop"] else "nothing to change")
        r.data = {"changed": [], "pr": None, **extra, **({"wait": None, "no_wait": []} if several else {})}
        emit(r, ns.dry_run)
        return 0
    if ns.pr and not ns.dry_run:    # a local edit may follow another; only a PR must carry nothing else
        gitops.require_clean(repo)

    r = Report(title=title)
    for g in groups:
        if g["noop"]:
            r.will_do.append(g["noop"])
        r.will_do.extend(g["lines"])
    r.will_do.append("regenerate ApplicationSets and manifests (render.py)")
    if ns.pr:
        r.will_do.append("[outward] open a pull request (branch system/set-…)")
    envs_changed = [g["env"] for g in changed_groups]
    if ns.dry_run:
        if several:
            extra = {**extra, **dict(zip(("wait", "no_wait"), wait_hint(app_dir, envs_changed, ns.system)))}
        r.data = {"pr": None, **extra}
        emit(r, True)
        return 0

    before = snapshot(repo)
    for g in changed_groups:
        apply_group(envs, g)
    gitops.save(app_dir, y, data)
    try:
        gitops.render(repo)
    except PlatformError:
        restore(repo, before)
        raise
    changed = gitops.rendered_changes(repo)
    r.did.extend(line for g in groups for line in g["lines"])
    r.did.append(f"updated system.yaml and regenerated {len(changed)} file(s)")
    url = None
    if ns.pr:
        if several:
            branch = "system/set-" + "-".join(gitops.slug(e) for e in envs_changed)
            body = ("`/system:set`: changes several environments.\n\n"
                    + "\n".join(f"- {g['env']}: {', '.join(g['wanted'])}" for g in changed_groups)
                    + "\n\nGenerated files regenerated by `devbox run render`.")
            url = gitops.open_pr(repo, branch, pr_title(changed_groups), body)
        else:
            env, keys = first["env"], " ".join(first["wanted"])
            url = gitops.open_pr(repo, f"system/set-{gitops.slug(env)}", f"chore(system): set {env} {keys}", f"`/system:set --env {env}`: changes {keys} of environment {env}. Generated files regenerated by `devbox run render`.")
        r.did.append(f"opened {url}")
        r.next_steps.append("review and merge the PR; Argo syncs after the merge")
    else:
        r.next_steps.append("review the diff, run `devbox run validate`, then commit (or re-run with --pr)")
    for g in changed_groups:
        if g["secret"]:
            found = origin_remote(repo)
            slug = gh_repo(found[1], found[0]) if found else "<owner>/<repo>"
            r.next_steps.append(f"set the secret: `gh secret set {g['secret']} -R {slug}`")
    if several:
        wait, no_wait = wait_hint(app_dir, envs_changed, ns.system)
        extra = {**extra, "wait": wait, "no_wait": no_wait}
        if wait:
            r.next_steps.append(f"after the merge, wait once: `{wait}`")
        r.next_steps.extend(f"{e} runs no app: it needs no wait" for e in no_wait)
    r.undo.append("discard the working-tree changes under applications and bootstrap")
    r.data = {"changed": changed, "pr": url, **extra}
    emit(r, False)
    return 0
