"""Gates and fixed output lines of `instance rollback` (spec 256): pure functions, no I/O."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

import autonomy
import gitops

DEV_LINE = "dev follows main: the next merge to main pins dev again"
_SHA = re.compile(r"sha-([0-9a-f]{40})")


def reason_problem(env: str, reason: str | None, dry_run: bool) -> str | None:
    """A staging or prod rollback that is not a dry run needs a reason of three words."""
    if dry_run or env not in ("staging", "prod"):
        return None
    if len((reason or "").split()) >= 3:
        return None
    return f"--reason needs at least three words for a {env} rollback"


def confirm_problem(env: str, confirm: str | None) -> str | None:
    """`--confirm` is valid only as `prod` together with `--env prod`."""
    if not confirm:
        return None
    if confirm == "prod" and env == "prod":
        return None
    return "--confirm prod belongs to --env prod"


def unattended(environ: Mapping[str, str]) -> bool:
    """True when the run has no person at the keyboard."""
    return bool(environ.get("CPLAT_HEADLESS") or environ.get("CPLAT_UNIT"))


def autonomy_problem(
    env: str,
    levels: Mapping[str, str],
    unattended: bool,  # noqa: A002 - name fixed by the contract
    dry_run: bool,
    components: Sequence[str] = (),
) -> str | None:
    """Why an unattended run may not roll back; `levels` maps component to its level in `env`."""
    if dry_run or not unattended:
        return None
    if env == "prod":
        c = " ".join(components) or "<component>"
        return f"an unattended run never rolls back production: a person runs /instance:rollback {c} --env prod"
    need = autonomy.LEVELS.index("act")
    for comp, level in levels.items():
        if level not in autonomy.LEVELS or autonomy.LEVELS.index(level) < need:
            return f"{comp} in {env}: autonomy level {level} does not let an unattended run roll back (needs act)"
    return None


def about_line(pairs: Sequence[tuple[str, str, str]]) -> str:
    """The preview line of a production rollback; pairs are (component, current, previous)."""
    parts = ", ".join(f"{c} {cur} → {prev}" for c, cur, prev in pairs)
    return f"ABOUT TO ROLL BACK PRODUCTION: {parts}; re-run with --confirm prod"


def digest_line(previous: str, start: str, end: str) -> str:
    return f"digest check not applied: {previous} ran in prod from {start} to {end}"


def db_warnings(component: str, previous: str, databases: Sequence[str], migrate: bool) -> list[str]:
    """One warning per database; with `migrate` and no database, one for `its database`."""
    dbs = list(databases) or (["its database"] if migrate else [])
    return [
        f"WARNING: {component} uses {db}: schema changes made since {previous} are not undone; "
        f"check that {previous} runs on the current schema"
        for db in dbs
    ]


def _short(text: str) -> str:
    return _SHA.sub(lambda m: "sha-" + m.group(1)[:7], text)


def title(pairs: Sequence[tuple[str, str, str]], env: str) -> str:
    """PR title; pairs are (component, current, previous). sha tags are shortened to 7 hex."""
    if len(pairs) == 1:
        c, cur, prev = pairs[0]
        return _short(f"chore(rollback): {c} {env} {cur} → {prev}")
    return _short(f"chore(rollback): {' '.join(p[0] for p in pairs)} {env}")


def branch(names: Sequence[str], env: str) -> str:
    return f"rollback/{gitops.slug('-'.join(names))}-{env}"


def body(
    components: Sequence[tuple[str, str, str, int | None, str | None]],
    env: str,
    reason: str | None = None,
    digest_lines: Sequence[str] = (),
    warnings: Sequence[str] = (),
    dev: bool = False,
) -> str:
    """PR body. `components` holds (name, previous, current, undone_pr_number|None, undone_title|None);
    `dev` adds the dev-follows-main line; prod is detected from `env`. Full tags are kept."""
    names = ", ".join(c[0] for c in components)
    out = [f"Rollback of {names} in {env}.", ""]
    for name, prev, cur, num, ttl in components:
        undoes = f"; undoes #{num} {ttl}" if num is not None and ttl else (f"; undoes #{num}" if num is not None else "")
        out.append(f"- {name}: `{prev}` (was `{cur}`{undoes})")
    sections: list[list[str]] = []
    if reason:
        sections.append([f"Reason: {reason}"])
    if digest_lines:
        sections.append(list(digest_lines))
    if warnings:
        sections.append(list(warnings))
    if dev:
        sections.append([DEV_LINE])
    if env == "prod":
        sections.append(["**Production rollback — review carefully.**"])
    for s in sections:
        out.append("")
        out.extend(s)
    return "\n".join(out) + "\n"
