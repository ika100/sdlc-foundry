#!/usr/bin/env python3
# /// script
# dependencies = ["pyyaml", "ruamel.yaml"]
# ///
"""cplat — deterministic implementation of the sdlc-foundry commands, grouped by noun (5.0).

The slash commands (plugins/*/commands/*.md) are thin: they run this script with --dry-run, show the plan to the user,
and run it for real. Everything that can be code is code (and has tests in tests/cplat).

  cplat system new <manifest.yml> [--resume] [--no-github] [--dry-run]   create a system repo + all component repos, one component PR
  cplat system status [--context KUBE_CONTEXT] [--json]   one table: components by environment, CI, Argo sync/health
  cplat system ship start|status|phase|publish|next|repo|entry|complete|escalate|finish|gate ...   /system:ship: a product spec → every repo → dev
  cplat system plan publish <spec> [--no-merge]   /system:plan: push, open the plan PR, merge it on green CI
  cplat system release [wait] [--timeout T]   release every component with unreleased changes: one detached driver, then wait (spec 237)
  cplat system wait --env ENV [<component>…] [--revision SHA] [--refresh] [--timeout S] [--context C]   until Argo CD runs main's head (spec 143)
  cplat system autonomy show|set|pause|resume|undo|approve ...   /system:autonomy: autonomy per environment, pause, undo, approve
  cplat component new <name> <description…> [--type service|website|library] [--lang python|java|go|typescript|csharp] [--system OWNER/REPO] [--dry-run]
  cplat component add|set|remove <component…> [--type T] [--lang L] [--expose] [--env K=V] [--instance ENV --replicas N] [--from-k8s] [--pr]
  cplat component ship start|status|phase|pr|land|deploy|wait|escalate|finish|gate ...   /component:ship: spec → merged PR → dev
  cplat component build schedule|merge|tests|deps|state|replan-land|replan-commit|replan-abort|resolved ...   /component:build Phase 2
  cplat component ready [--clean] [--repo DIR]   pre-flight: the shape's agents' plugins are installed here; --clean: a clean tree (a reformatted-only .claude/settings.json is restored)
  cplat component release target|wait|gates ...   /component:release: the commit to tag and the version; main's ci run on it (--tag: the tag's run); the gates
  cplat plan merge <tN> <tM> [--spec ID] [--reason R]   fold task tN into the later task tM that depends on it (spec 186)
  cplat cluster new <name> [--org O] [--public] | add <owner>/<repo> [--name S] | remove <system>   the cluster repo and the systems it installs
  cplat cluster promote <cluster> [--context C] [--component-dir NAME=DIR]... [--dry-run] [--json]   one PR: the cluster runs what the one before it runs (spec 201)
  cplat cluster wait [<cluster>] [--refresh] [--timeout S] [--context C]   until the cluster's root applications run main's head (spec 143)
  cplat next [--json] [--ascii] [--later ITEM]... | next answer --shown-at ISO --option ID [--item REF]...   where you are in the delivery process and what waits for you (spec 192)
  cplat roadmap [--json] [--repo-dir DIR]   the repo's goals (docs/roadmap.md) and how far their specs are
  cplat api list [--system NAME] [--repo-dir DIR] [--json]   the system's APIs with type, provider and consumers
  cplat resource add|remove postgres [--version N]   the system's database resource (system.yaml)
  cplat resource upgrade <resource> --to MAJOR --env ENV [--context C] [--wait] [--json]   one environment's major upgrade, as a PR
  cplat resource backup <db> --env ENV [--to BUCKET] [--schedule CRON] [--retention Nd|Nw] [--off] [--dry-run] [--pr] [--context C] [--json]   set a database's scheduled backup, or one base backup now
  cplat resource restore <db> --env ENV (--to TIME|latest | --switch | --discard) [--confirm prod] [--context C] [--dry-run] [--json]   restore a database
  cplat resource query <db> --env ENV [--copy gN] "<sql>" [--json] [--app APP] [--repo-dir DIR] [--context C]   read one statement, read-only
  cplat system restore <env> [--backup NAME or latest] [--replace] [--confirm prod] [--context C] [--json]   restore an environment from its Velero backup
  cplat instance promote <component…|--all> --to <env> [--version V] [--sha S] [--pr]
  cplat instance rollback <component…> --env <env> [--to V] [--reason "<text>"] [--confirm prod] [--dry-run]
  cplat instance secret set <component>/<env> <secret> <KEY> | list [--env dev]   remote secrets of the local cluster (values never go to git)
  cplat instance verify [ENV] [--base-url URL] [--spec SPEC] [--no-retry] [--json]   the repo's smoke tests against a deployment
  cplat issue triage list|show|setup-labels|apply ...   issue intake (labels and comments only after you confirm; closes only confirmed rows)
  cplat platform doctor [--json]
  cplat platform versions [--json] [--diff REF] [--changelog]   the versions table of this release; what changed since REF
  cplat platform update [--migrate] [--data KEY=VALUE] [--dry-run]
  cplat platform fleet update [--owner O] [--only owner/name] [--ref TAG] [--dry-run] [--json]   bring every platform repo to this release
  cplat platform release [--version X.Y.Z] [--dry-run] [--confirm merge|tag]   prepare, merge, tag and publish a platform release
  cplat platform rules check|rebaseline [--only PATH …] [--json] [--reason WHY] every prompt rule classified, reasoned and marked (spec 168)
  cplat platform change-quality [--since vX.Y.Z] [--json]   fix causes, blast radius, change-failure rate (spec 223)
  cplat platform app token|git-credential|setup ...   the owner's GitHub App mints CI and dispatcher tokens (spec 242)
  cplat platform gate-samples refresh [--check] [--since REF] [--reason TEXT] | leftovers [--json] [--remove OWNER/NAME]   refresh the gate samples (spec 298)
  cplat platform runs init|flush|report|begin|phase|end|agent|gate|usage|benchmark|compare ...   private run records, agent metrics, usage and cost
  cplat system set --env ENV [--promote RULE] [--policy POLICY] [--host HOST] [--observability lgtm|none|off] [--notify TARGET|off]   one environment's promote rule, policy, host, observability or alert notify target
  cplat runs [--json] [--since DAYS] [--repo OWNER/NAME] [--spec ID]   the run list (active and recent runs)
  cplat needs [--json] [--repo-dir DIR] [--system NAME]   what waits for your decision
  cplat notify [--once | --loop] [--repo-dir DIR]   notifications and digests of a system (notify.yaml)
  cplat platform retro [--week W] [--json] [--out DIR] | propose --dir DIR | post [--dir DIR]   weekly platform retro

Plumbing keeps its name:
  cplat shape [--repo DIR]             shape + agent routing for the orchestrators; `shape check` is the platform's shape contract
  cplat feedback --title T [--what …] [--details-file F] [--submit]   draft (and file) a platform issue, secrets removed
  cplat model show [--json] [--app APP] [--repo-dir DIR]   the declared domain model of a system repo
  cplat spec new|check|approve|set-status|task-done|hash|trace|index|list|migrate ...   feature specs in docs/specs/ (ADR-026)
  cplat taint status | clear <session-id>|--all   sessions that read secret material; only a person clears them
  cplat stops hook                     the session hook that shows dispatcher stops (spec 300)
  cplat gitlock hook                   PreToolUse hook: clears a stale empty index.lock before an unattended agent's git write
  cplat adr add <slug> --decision "<one line>" [--offline]   the next ADR from the template and its index row
  cplat pr wait|open…   wait <number|url> [-R owner/repo] [--merge]: CI watch; open --title T: commit -s, push, PR in one step
  cplat dispatch start|plan|status|wait|report|inbox|pause|resume|slots|prioritize|skip|hold ...   run the backlog in slots (spec 167)
  cplat quiet [--raw] <script> | test-fast [--repeat N] -- <test args>  run it with output in a log: one line on success, the failure summary and log path on failure (--raw: the tail)
  cplat validate plan|run|final [--base REF] [--full] [--risk low|medium|high]   change-aware validation of the inner loop
  cplat waits handover [--repo-dir DIR]   the result of the waits a headless session left running (spec 202)
  cplat events [--after ID] [--follow] [--kind K] [--repo R] [--once] [--timeout S] [--json]   the local events a waiting session reads (spec 282)
  cplat headless <prompt> [--max-runs N] [--max-minutes M] [--quiet HH:MM-HH:MM]   unattended claude -p runs that resume
  cplat deps findings|patch|report ...   patch fixable dependency findings of a red security gate
  cplat alerts poll [--dry-run] [--app APP]   firing alerts become issues
  cplat alerts notify-secrets   the notify secret names for the alerts workflow
  cplat tokens check --secret NAME [--secret NAME ...]   probe the platform tokens this repo holds; one issue per expiring or rejected one
  cplat budget show|gate|attempt|stage|resume ...   one budget per run tree, no-progress stops, verified stages for resume
  cplat adopt --type SHAPE [--data KEY=VALUE]   bring an existing repo onto the platform template
"""
from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import core  # noqa: E402
import localport  # noqa: E402
import waitdetach  # noqa: E402

if os.environ.get("SDLC_DEPS_TRACE"):   # spec 212: started from a recorded test run, record what this process touches
    import depstrace
    depstrace.child()

# noun -> verb -> (module, argv prefix put before the remaining args)
NOUNS: dict[str, dict[str, tuple[str, list[str]]]] = {
    "system": {"new": ("newapp", []), "status": ("status", []), "ship": ("appship", []), "plan": ("sysplan", []),
               "restore": ("envrestore", []), "release": ("sysrelease", []),
               "set": ("systemset", []), "autonomy": ("autonomycmd", []), "wait": ("envwait", ["system"]),
               "github-access": ("ghaccess", [])},
    "component": {"new": ("newsvc", []), "add": ("compose", ["add"]), "set": ("compose", ["set"]), "remove": ("compose", ["remove"]),
                  "ship": ("ship", []), "build": ("buildcmd", []), "release": ("comprelease", []),
                  "ready": ("plugincheck", [])},
    "cluster": {"new": ("clusterrepo", ["new"]), "add": ("clusterrepo", ["add"]), "remove": ("clusterrepo", ["remove"]),
                "promote": ("clusterpromote", ["promote"]), "wait": ("envwait", ["cluster"])},
    "api": {"list": ("apilist", [])},
    "resource": {"add": ("addon", ["add"]), "remove": ("addon", ["remove"]),
                 "backup": ("dbbackup", []), "restore": ("dbrestore", []), "query": ("dbquery", []), "upgrade": ("upgrade", [])},
    "instance": {"promote": ("promote", []), "rollback": ("rollback", []), "secret": ("secret", []), "verify": ("smoke", ["run"])},
    "issue": {"triage": ("triage", [])},
    "platform": {"doctor": ("doctor", []), "update": ("update", []), "versions": ("versions", []), "fleet": ("fleet", []), "runs": ("runs", []), "retro": ("retro", []),
                 "release": ("platrelease", []), "pr-check": ("house_rules", []), "eval-gate": ("evalgate", []), "rules": ("rulescheck", []),
                 "hold": ("holdcmd", []), "change-quality": ("changequality", []), "app": ("ghapp", []),
                 "gate-samples": ("gate_refresh", [])},
}

PLUMBING = {
    "shape": "shapecmd", "feedback": "feedback", "model": "modelcmd", "spec": "spec", "pr": "pr", "quiet": "quiet", "validate": "validate",
    "headless": "headless", "deps": "deps", "alerts": "alerts", "tokens": "tokens", "budget": "budget", "adopt": "adopt",
    "needs": "needs", "notify": "notify", "dispatch": "dispatch", "adr": "adrcmd", "plan": "plancmd",
    "next": "nextcmd", "waits": "waitdetach", "roadmap": "roadmap", "taint": "taint",
    "gitlock": "gitlockhook", "events": "eventscmd", "stops": "stopnotice",
}

RUNLIST_VALUED = ("--since", "--repo", "--spec")

_REPORT_HINT = ("  This looks like a platform bug. Run `/issue:report` (or `cplat feedback --title ...`) to file it; "
                "nothing is sent without your OK.")


def _file_crash(argv: list[str], exc: Exception) -> list[str]:
    """Spec 088: inside a recorded run the crash is filed or +1'd at once; otherwise (or if the hook fails) the hint."""
    try:
        import autoissue   # lazily: a broken import must not stop cplat from starting
        import runs
        cwd = Path.cwd()
        rid = runs.current(cwd)
        if rid:
            return autoissue.file_crash(argv, exc, rid, cwd).lines
    except Exception:  # noqa: BLE001  (the hook never changes a crash's exit code)
        pass
    return [_REPORT_HINT]


_GONE = "was removed in 6.0: `cplat next` and `cplat needs` show what waits for you"


def _removed(argv: list[str]) -> str:
    """Spec 273: the line for a removed name (fixed text, never the caller's words), or "". Nothing is imported."""
    if argv[:2] == ["ui", "notify"]:
        return "`cplat ui notify` is `cplat notify` in 6.0"
    if argv[:1] == ["explore"]:
        return '`cplat explore` was retired in 7.0: use `cplat spec related "<topic>"`'
    if argv[:1] == ["ui"]:
        return f"`cplat ui` {_GONE}"
    if argv[:2] == ["platform", "ui"]:
        return f"`cplat platform ui` {_GONE}"
    return ""


def _resolve(argv: list[str]) -> tuple[str, list[str], str] | int:
    """(module, its argv, label of the command), or the exit code after printing."""
    name = argv[0] if argv else ""
    if name in ("-h", "--help"):
        print(__doc__)
        return 0
    if name == "runs" and all(a.startswith("-") or (i and argv[i].lstrip("-").isdigit()) or (i and argv[i - 1] in RUNLIST_VALUED)
                              for i, a in enumerate(argv[1:], 1)):
        return "runlist", argv[1:], name   # spec 122: the verb-less form lists runs
    removed = _removed(argv)
    if removed:
        print(removed, file=sys.stderr)
        return 2
    if name in PLUMBING:
        return PLUMBING[name], argv[1:], name
    if name in NOUNS:
        verbs = NOUNS[name]
        if len(argv) > 1 and argv[1] in ("-h", "--help"):
            print(__doc__)
            return 0
        if len(argv) < 2 or argv[1] not in verbs:
            print(f"usage: cplat {name} <verb> ...  (verbs: {' '.join(verbs)})", file=sys.stderr)
            return 2
        module, prefix = verbs[argv[1]]
        return module, [*prefix, *argv[2:]], f"{name} {argv[1]}"
    print(__doc__)
    return 2


def main(argv: list[str]) -> int:
    """Under `cplat headless` a wait command runs detached (spec 202); the detached child records its result at its end."""
    if waitdetach.wanted(argv):
        return waitdetach.front(argv)
    child = os.environ.get("CPLAT_WAIT_CHILD")
    if not child:
        return _main(argv)
    code = 70
    try:
        code = _main(argv)
        return code
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        raise
    finally:
        waitdetach.finish_child(child, code, argv)


def _main(argv: list[str]) -> int:
    localport.reset()       # spec 199: one invocation asks docker at most once per cluster
    for stream in (sys.stdout, sys.stderr):      # #335: a file or a pipe gets each line at once, not all of it at exit
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(line_buffering=True)
    label = " ".join(argv[:1])
    try:
        resolved = _resolve(argv)
        if isinstance(resolved, int):
            return int(resolved)          # a plain exit code: CodeQL otherwise follows the tuple branch into the wait record
        modname, rest, label = resolved
        module = __import__(modname)
        return module.main(rest)
    except BrokenPipeError:     # the reader of stdout went away: quiet exit 141, no crash report
        with contextlib.suppress(OSError, ValueError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    except core.PlatformError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        if e.hint:
            print(f"  fix: {e.hint}", file=sys.stderr)
        return getattr(e, "exit_code", 1)
    except Exception as e:  # noqa: BLE001  (an unexpected crash is a platform defect, not a user error)
        print(f"ERROR: unexpected failure in `cplat {label}`: {type(e).__name__}: {e}", file=sys.stderr)
        for line in _file_crash(argv, e):
            print(line, file=sys.stderr)
        if os.environ.get("CPLAT_DEBUG"):
            raise
        return 70


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
