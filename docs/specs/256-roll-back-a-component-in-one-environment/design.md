# Design — 256 Roll back a component in one environment

## Decisions

- A rollback is a forward pin PR that writes an older pin value. The value comes from the environment's own pin history in git: the `overlays/<env>/<component>/kustomization.yaml` log on `main`. It is not a `git revert`, so later unrelated changes stay, and a multi-component promotion rolls back only the named component (A1, A3). This is a new delivery pattern that the autonomy engine will call later (AC-124.15). Decision record: [ADR-159](../../adr/159-rollback-pins-from-environment-history.md).
- History reading moves into one new module, `pinhistory.py`. It generalises `promote._dev_pins_before` per environment, and `_dev_pins_before` now delegates to it, so the dev form (AC-256.5) and the new command read history the same way.
- The command is a new verb `cplat instance rollback` in its own module `rollback.py`, not a flag of `promote`. Promote's argument rules (source = previous environment, `--version` semantics, digest gate) do not fit a rollback, and a separate verb keeps `/instance:promote` byte-for-byte unchanged in behaviour (AC-256.7). It reuses `gitops.open_pr`, `gitops.render`, `model.write_pin`, `registry.digests` and `gitops.discard_changes`.
- The gates are pure functions in `rollback_gates.py`: reason, confirmation, the unattended and autonomy check, the output lines and the database warning. They need no git and no gh, so they can be built and unit-tested in parallel with the history module.
- "Unattended" means `CPLAT_HEADLESS` or `CPLAT_UNIT` is set, as `ship_handoff.in_headless` and `clusterpromote` read it. The autonomy level checked is the instance's `autonomy.effective` from `model.load_dir` (the lower of the environment level and the instance `max`).
- An open PR that would collide is found by its **files**, not its branch name: any open PR that changes `applications/<system>/overlays/<env>/<component>/kustomization.yaml`. Branch names joined from hyphenated component names are ambiguous, and a hand-made pin PR collides just as much.
- The PR that set the current version is asked from GitHub (`repos/<slug>/commits/<sha>/pulls`), so it works for squash and merge-commit histories. When that lookup returns nothing, the command falls back to `(#<n>)` in the commit subject, then to the commit itself.
- Departs from the literal title `chore(rollback): <c> <e> <current> → <previous>` for `sha-<40>` tags: the title shows such a tag as `sha-<first 7>`, because two 44-character tags break the 72-character title rule and `pr_rules.fit` would cut the title mid-tag. Release tags (`X.Y.Z`) appear in full, and the body always carries the full tags.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/pinhistory.py` | read one pin's history from git; previous-version rule; when a tag ran | new |
| `scripts/cplat/rollback_gates.py` | pure gate checks and output lines | new |
| `scripts/cplat/rollback.py` | `cplat instance rollback`: parse, check, write pins, render, open PR | new |
| `scripts/cplat/promote.py` | `_dev_pins_before` delegates to `pinhistory` | changed (no behaviour change) |
| `scripts/cplat/cplat.py` | `instance` noun gets `"rollback": ("rollback", [])` | changed |
| `plugins/instance/commands/rollback.md` | `/instance:rollback` | new |
| `plugins/instance/commands/promote.md` | step 4 names `/instance:rollback` | changed |

## Contract

### CLI

```
cplat instance rollback <component...> --env <dev|staging|prod> [--to <version>] [--reason "<text>"]
                        [--confirm prod] [--dry-run] [--json] [--system <name>] [--repo-dir <dir>]
```

- Run in a gitops-app repo. Like promote, it first runs `gitops.say_sync(repo, pr=not dry_run)`, and a real run needs a clean tree (`gitops.require_clean`).
- `--to <version>` is for one component only. Given with several, it fails: `--to names the version of one component`. A leading `v` is stripped when the history holds the plain `X.Y.Z`.
- Without `--dry-run`, the command always opens the PR. There is no `--pr` flag.
- Exit codes: `0` for a preview, or when the PR was opened. `1` for every refusal, and for prod without `--confirm prod` after the preview. Other errors (git or gh failures) are a `PlatformError`, which also exits 1.
- Refusals are a `PlatformError`: one `ERROR: <line>` line plus an optional `fix:` line. Nothing is written for any component (all or nothing, A2).

### Order of checks (all before any write)

1. Arguments: `--env` is one of `model.ENVIRONMENTS`. `--confirm` is only valid as `--confirm prod` with `--env prod`; otherwise: `--confirm prod belongs to --env prod`.
2. Per component: it is a component of the system, and it has an instance in `<e>`.
3. Per component: no open PR changes its pin in `<e>`.
4. Per component: pin history. At least two distinct non-`latest` tags exist, the target is found (previous rule or `--to`), and the current pin equals the history's newest value.
5. Per component: the target image tag exists in the registry (`registry.digests(image, [target])`).
6. Gates: the unattended and autonomy check, then the reason (not on `--dry-run`), then the prod confirmation.

### Refusal lines (AC-256.4 and gates; `<c>`, `<e>`, `<v>` substituted)

| Case | Line |
|---|---|
| not a component | `<c> is not a component of <system>` |
| no instance | `<c> has no instance in <e>` |
| only one version ever | `<e> never ran another version of <c>` |
| every earlier version was rolled back from | `<c> in <e>: every earlier version was rolled back from; pick one with --to` (fix line lists the history) |
| `--to` not in history | `--to <v>: <e> never ran <v> of <c>` |
| image gone | `image <image>:<tag> is no longer in the registry` |
| open PR | `an open pull request changes <c>'s pin in <e>: <url>` |
| reason missing or short (staging, prod, not dry-run) | `--reason needs at least three words for a <e> rollback` |
| unattended, prod | `an unattended run never rolls back production: a person runs /instance:rollback <c> --env prod` |
| unattended, dev or staging below `act` | `<c> in <e>: autonomy level <level> does not let an unattended run roll back (needs act)` |
| render touched more than the pin | `the render changed more than the pins being rolled back: <paths>` (fix: `run scripts/render.py on main and merge its result first`) |

For the unattended and autonomy gate, `--dry-run` is allowed, because it changes nothing.

### Previous-version rule (A1, AC-256.1)

`pinhistory.changes()` returns the pin changes, newest first, keeping only commits where the tag value changed. Each change is `PinChange(commit, date, tag, before, subject, rollback)`:

- `before` is the tag before the change; it is `None` for the first.
- `rollback` is true when the subject matches `^chore\(rollback\):` or `^chore\(promote\): rollback\b` (the old dev form).
- `latest` is never a candidate.

Pseudocode:

```
current = changes[0].tag
skip    = {c.before for c in changes if c.rollback and c.before}
for c in changes:                       # newest first
    v = c.before
    if v and v != "latest" and v != current and v not in skip:
        return v
return None                             # -> "every earlier version was rolled back from" (or "never ran another")
```

Two rollbacks in a row step back two versions: v1→v2→v3, then a rollback to v2, then a rollback to v1. `--to` accepts any tag in `{c.tag} ∪ {c.before}` other than `current` and `latest`, including versions in `skip`.

`pinhistory.ran_between(changes, tag) -> (from_date, to_date) | None` gives the most recent period `tag` was pinned. It runs from the date of the change that set it to the date of the change that replaced it. Dates are `YYYY-MM-DD`, from the committer date.

### Output (text: a `core.Report`; each line below is a `will_do` line of the preview and a `did` line of the run)

- `<c>: <e> <current> → <previous> (rollback)`
- `<c>: current <current> set by PR #<n>: <title>`. Fallback when no PR is found: `<c>: current <current> set by commit <sha7>: <subject>`.
- prod only: `digest check not applied: <previous> ran in prod from <YYYY-MM-DD> to <YYYY-MM-DD>`
- per database resource (type `database`) the component uses, or once when it declares `migrate` (then `<db>` is the first database it uses, else `its database`): `WARNING: <c> uses <db>: schema changes made since <previous> are not undone; check that <previous> runs on the current schema`
- dev only: `dev follows main: the next merge to main pins dev again`
- with `--reason`: `reason: <text>`
- `[outward] open a pull request (branch rollback/…)`
- prod without `--confirm prod`, not dry-run: after the preview, print `ABOUT TO ROLL BACK PRODUCTION: <c> <current> → <previous>; re-run with --confirm prod`. Several components are joined with `, ` before `; re-run`. Then exit 1.
- next step after the PR: `review and merge; Argo rolls <e> after the merge`. For prod: `a person reviews and merges; the PR is never merged by cplat`.
- undo: `cplat instance rollback <c> --env <e> --to <current>`

`--json` adds these keys to the Report JSON:

```json
{"environment": "prod",
 "rollbacks": [{"component": "api", "current": "1.4.0", "previous": "1.3.2",
                "set_by": {"pr": 123, "title": "chore(promote): api staging→prod", "commit": "<40 hex>"},
                "digest_check": "not applied: 1.3.2 ran in prod from 2026-12-01 to 2026-12-18"}],
 "warnings": ["WARNING: api uses postgres: ..."],
 "reason": "Checkout fails since 1.4.0.",
 "confirm_needed": false,
 "pr": "https://github.com/<owner>/<repo>/pull/124"}
```

`set_by.pr` is `null` when no PR is found. `digest_check` is `null` outside prod. `pr` is absent on a preview.

### The pull request (AC-256.2)

- Branch: `rollback/<gitops.slug(c)>-<e>`. For several components: `rollback/<gitops.slug("a-b")>-<e>`.
- Title (one component): `chore(rollback): <c> <e> <current> → <previous>`. For several: `chore(rollback): <a> <b> <e>`. A `sha-<40>` tag appears in the title as `sha-<7>`.
- Body:

```
Rollback of <c…> in <e>.

- <c>: `<previous>` (was `<current>`; undoes #<n> <title>)

Reason: <reason>

digest check not applied: …          (prod)
WARNING: …                           (each database warning)
dev follows main: …                  (dev)

**Production rollback — review carefully.**   (prod)
```

- Contents: `model.write_pin(app_dir, e, c, previous)` for each component, then `gitops.render(repo)`. Every changed path must be the pin file of a rolled-back component in `<e>`, or a file under that overlay's directory; otherwise the command refuses (table above). Any failure calls `gitops.discard_changes`. `gitops.open_pr` commits and opens the PR, and the PR runs the gitops repo's normal CI. The command never merges, in any environment.

### `/instance:rollback` (AC-256.3)

1. Preview with `--dry-run` and show it verbatim.
2. Staging and prod need `--reason`. The person gives it; an unattended run takes it from the incident it acts on.
3. Prod: repeat the `ABOUT TO ROLL BACK PRODUCTION` and `WARNING:` lines, and pass `--confirm prod` only after the person's explicit yes (Hard rule, register key `prod-needs-explicit-confirm`).
4. Run without `--dry-run`.
5. After the merge, wait as `/instance:promote` step 5 says: `cplat system wait --env <e> --refresh`.

## Data

There is no new persisted data. The history is git itself. `system.yaml` is only read: it gives the `uses` and `migrate` keys for the warning.

## Tests

The testers' acceptance tests go in `tests/cplat/test_256_*.py`. They build a temporary gitops repo with real git commits of the pin file, and replace `rollback.gh`, `registry.gh` and `gitops.open_pr`, as `test_promote_*` does. Unit tests of the coders use other names (see plan.md).
