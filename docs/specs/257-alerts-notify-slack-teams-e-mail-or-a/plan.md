---
spec_id: 257-alerts-notify-slack-teams-e-mail-or-a
shape: platform
spec_hash: 143ec4051970
summary: The alert poll sends firing and resolved messages to Slack, Teams, e-mail or a webhook declared per environment, secrets passed by name
tasks:
  - id: t1
    title: Senders for slack, teams, webhook and email with one retry
    files: [scripts/cplat/alertsend.py, tests/cplat/test_alertsend_unit.py]
    covers: [AC-257.3, AC-257.4, AC-257.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Render validates observability.notify without changing manifests
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, templates/gitops-app/CLAUDE.md.jinja]
    covers: [AC-257.1, AC-257.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Notify config, secret names and secret slots in cplat
    files: [scripts/cplat/alertnotify.py, tests/cplat/test_alertnotify_unit.py]
    covers: [AC-257.1, AC-257.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: system set --notify adds or removes targets in one PR
    files: [scripts/cplat/systemset.py, scripts/cplat/cplat.py, plugins/system/commands/set.md, docs/rules/plugins/system/commands/set.yml, docs/rules/register.yml, plugins/system/README.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-257.2]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t5
    title: The poll turns issue actions into messages, retries and keeps notify state
    files: [scripts/cplat/alertdeliver.py, scripts/cplat/alertissues.py, scripts/cplat/alerts.py, tests/cplat/test_alertdeliver_unit.py]
    covers: [AC-257.3, AC-257.4, AC-257.5, AC-257.6, AC-257.7, AC-257.8]
    parallel_safe: true
    depends_on: [t1, t3]
    done: true
  - id: t6
    title: Alerts workflow passes only the named notify secrets to the poll
    files: [templates/gitops-app/.github/workflows/alerts.yml, templates/gitops-app/scripts/alert-poll.sh]
    covers: [AC-257.7, AC-257.8]
    parallel_safe: true
    depends_on: [t8]
    done: true
  - id: t7
    title: Alerts guide, domain model keys and changelog fragment
    files: [docs/ALERTS.md, docs/DOMAIN-MODEL.md, site/scripts/sync-docs.mjs, docs/self-hosted-runners.md, docs/changelog.d/257-alerts-notify.added.md]
    covers: [AC-257.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: Devbox script alert-notify-secrets for the gitops-app template
    files: [templates/gitops-app/devbox.json]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 257 Alerts notify Slack, Teams, e-mail or a webhook

The contract (keys, lines, payloads, state) is in [design.md](design.md). Level 1 is t1, t2, t3, t7 and t8. Level 2 is t4 (needs t3), t5 (needs t1 and t3) and t6 (needs t8).

## t1 — Senders for slack, teams, webhook and email with one retry

**Files:** scripts/cplat/alertsend.py, tests/cplat/test_alertsend_unit.py
**Covers:** AC-257.3, AC-257.4, AC-257.6
**Goal:** build one message per target type exactly as design.md, Messages, describes it, and deliver it with a 10 s timeout and one retry. The result is a reason that never holds the secret.

**Implementation notes:**
- `@dataclass Message(event, alert, severity, system, environment, component, summary, issue, signature, at, duration_s=None)` with `to_json()` / `from_json()`. The state file stores messages.
- `webhook_body(m) -> dict`, `slack_body(m) -> dict`, `teams_body(m) -> dict`, `email_message(m, to, sender) -> EmailMessage`. Durations print as `<H>h <MM>m`. Slack escapes `&`, `<` and `>`.
- Seams that tests replace and that never raise: `http_post(url, body: bytes, headers, timeout) -> (status, reason)` returns `(0, "timeout")` or `(0, "connection failed")`. `smtp_send(url, msg, timeout) -> str | None` returns None on success, else a reason.
- `send(to, secret, m, address=None) -> str | None`. It checks the scheme first (`https://`, or `smtps://` for email) and returns `the secret is not an https:// URL` without the value. On failure it sleeps 2 s (a seam, `_sleep`) and tries once more. Reasons are only `HTTP <code>`, `timeout`, `connection failed` or the scheme reason.
- The SMTP URL is parsed with `urllib.parse` (user and password unquoted, port default 465, `from` query). The sender is chosen as design.md describes.

**Done when:** the unit tests show each payload shape, the retry once, that no reason contains the URL, the host, the user or the password, and that an `http://` secret is refused.

## t2 — Render validates observability.notify without changing manifests

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, templates/gitops-app/CLAUDE.md.jinja
**Covers:** AC-257.1, AC-257.8
**Goal:** `devbox run render` accepts a valid `notify` and fails with the exact one-line messages of design.md's validation table. Rendered output stays byte-identical with or without `notify`.

**Implementation notes:**
- `validate_notify(obs, where)` is called at the end of `validate_alerts`. It follows the table order: list shape, at most three, `alerts: false`, then per item the mapping, `://` in any value, unknown key, `to`, `secret` (regex `^ALERTS_NOTIFY_[A-Z0-9_]+$`), `severity` (`ALERT_SEVERITIES`), `address`.
- Do not touch `model_document` or any rendering path. `notify` stays out of all output.
- Docstring example (the `system.yaml` comment near line 47): add one `notify:` line with a `slack` target and a comment on the secret.
- `CLAUDE.md.jinja`, the alerts paragraph: one sentence on `notify`, the `ALERTS_NOTIFY_` secret and `/system:set --notify`.
- Copy to `system_render.py` with `uv run scripts/sync-template-copies.py`. `--check` must pass.

**Done when:** the AC-257.1 and AC-257.8 render acceptance tests pass, and `scripts/sync-template-copies.py --check` passes.

## t3 — Notify config, secret names and secret slots in cplat

**Files:** scripts/cplat/alertnotify.py, tests/cplat/test_alertnotify_unit.py
**Covers:** AC-257.1, AC-257.7
**Goal:** the cplat side of the config. It parses and checks targets with the same lines as render, lists the secret names a repo needs, and reads the slot variables the workflow passes.

**Implementation notes:**
- `TO = ("slack", "teams", "email", "webhook")`, `SECRET = re.compile(r"^ALERTS_NOTIFY_[A-Z0-9_]+$")`, `SLOTS = 9`.
- `@dataclass(frozen=True) Target(env, to, secret, severity="warning", address=None)` with `key` = `f"{env}/{to}/{secret}"`.
- `check_targets(env, obs: dict) -> list[Target]` raises `ValueError(<line>)` with design.md's exact lines (shared by `systemset` and the poll).
- `load_targets(app_dir) -> dict[str, list[Target]]` reads the raw `system.yaml` (not `model`). On an invalid config it raises `ValueError` with the line.
- `secret_names(repo_dir) -> tuple[list[str], list[str]]`: (the first nine, the left-out ones) over `applications/*/system.yaml`, sorted and distinct, filtered by `SECRET`. It never raises.
- `secrets_from_env(environ) -> tuple[bool, dict[str, str]]` as design.md describes. Empty values are dropped.

**Done when:** the unit tests cover every validation line, the nine-slot split, the name filter (a `PLATFORM_APP_PRIVATE_KEY` name is never listed) and env parsing.

## t4 — system set --notify adds or removes targets in one PR

**Files:** scripts/cplat/systemset.py, scripts/cplat/cplat.py, plugins/system/commands/set.md, docs/rules/plugins/system/commands/set.yml, docs/rules/register.yml, plugins/system/README.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-257.2
**Goal:** `/system:set --env <env> --notify <to>=<SECRET>[,severity=<s>][,address=<a>]` opens one PR that adds the target and prints the `gh secret set` step. `--notify off` removes all targets of that environment.

**Implementation notes:**
- `--notify` is a `_Key` flag, `"notify"` goes into `KEYS`, and the "nothing to change" hints list `--notify`.
- `check_notify(env, value, conf)`: parse `off` or `<to>=<SECRET>,k=v…`, refuse an environment without `observability`, build the resulting list (replace same `to`+`secret`, else append), and run `alertnotify.check_targets`. A `ValueError` becomes `PlatformError(line)`.
- `plan_group` / `apply_group`: the will_do / did and no-op lines from design.md. Writing uses `add_nested_key(conf, "observability", "notify", list)` (a `CommentedSeq` of flow-style maps); `off` pops `notify`.
- Next step after the PR line: ``set the secret: `gh secret set <SECRET> -R <owner>/<repo>` ``, with the slug from `origin` (`core.parse_remote`, `core.gh_repo`). `--json` data gets `notify_secret`. The command never reads or prints a value.
- `cplat.py` usage: add `--notify` to the `system set` line, and add a line `cplat alerts notify-secrets   the notify secret names for the alerts workflow`.
- `set.md`: add `--notify` to the description and to the keys paragraph (secret step, `off`). Keep the prompt within `baseline.prompt_bytes` by tightening, or follow docs/rules/README.md, Raise the baseline. Update `set.yml` if the paragraph's rule wording changes, and run `cplat platform rules check`.
- Bump the `system` plugin to 1.29.0 in `plugin.json` and `marketplace.json`. Update the README row.

**Done when:** the AC-257.2 acceptance tests pass, along with `tests/cplat/test_system_set.py`, `tests/cplat/test_251_system_set_environments.py`, `cplat platform rules check` and `devbox run validate`.

## t5 — The poll turns issue actions into messages, retries and keeps notify state

**Files:** scripts/cplat/alertdeliver.py, scripts/cplat/alertissues.py, scripts/cplat/alerts.py, tests/cplat/test_alertdeliver_unit.py
**Covers:** AC-257.3, AC-257.4, AC-257.5, AC-257.6, AC-257.7, AC-257.8
**Goal:** after each application's `reconcile`, send the messages its actions call for (design.md, Which action sends what). Retry undelivered ones on later polls for at most one hour. Print the exact lines, keep exit 0 when nothing failed and exit 1 on any notify error.

**Implementation notes:**
- `alertissues.Action` gains `alert: Alert | None = None` and `signature: str = ""`. Fill `alert` for file, fired-again, reopen and defer (dry run included). Fill `signature` for resolve from `_SIGNATURE`. No other behaviour changes.
- `alertdeliver.run(actions, *, app, targets, state, secrets: tuple[bool, dict], gitops_repo, now, dry_run) -> NotifyResult(lines, red, state)`. `targets` is empty when the app has no `notify`, and then it returns `([], False, state)` with no other work (AC-257.8).
- Preflight: the old-workflow line once per poll (tracked by the caller), then one line per target whose secret is missing or beyond the nine slots.
- Firing: severity filter, skip env `*`, one message per target, record `firing[signature]` with `delivered`. Resolve: only to `delivered`, then delete the record. Cap: one summary per target from the `defer` actions.
- Dry run: only `would notify <env> <to>: <alert> <event>` lines, no sends, state unchanged.
- Pending: oldest first before the new messages. Apply the `polls`/`since` drop rule from design.md, Data. A missing secret or an old workflow counts as a failed attempt.
- `alerts.poll`: load targets per app with `alertnotify.load_targets`. A `ValueError` prints `ERROR: notify: <line>` and turns the run red. Pass `state["notify"][app]`, and merge the result into the written state under `notify` only when non-empty. `apps` keeps its format and `STATE_VERSION` stays 1.
- `alerts.main`: subcommand `notify-secrets [--repo-dir]` writes `slot<n>=` to `$GITHUB_OUTPUT` (else stdout), prints the summary lines and exits 0.
- Every transport call goes through `alertsend.send`. Lines run through `autoissue.scrub` as a second guard.

**Done when:** the AC-257.3 to AC-257.8 acceptance tests pass, `tests/cplat/test_alerts_poll.py` and the alertissues tests still pass, and the unit tests cover the drop after four polls, the resolved-only-to-delivered rule and no state key without `notify`.

## t6 — Alerts workflow passes only the named notify secrets to the poll

**Files:** templates/gitops-app/.github/workflows/alerts.yml, templates/gitops-app/scripts/alert-poll.sh
**Covers:** AC-257.7, AC-257.8
**Goal:** the workflow has the `notify` step and the nine slot pairs plus `ALERTS_NOTIFY_WORKFLOW: "1"` exactly as design.md, Workflow → poll, shows. A failing names step never stops the poll.

**Implementation notes:**
- The step `id: notify`, `continue-on-error: true`, `run: devbox run alert-notify-secrets` goes before `Poll`. In `Poll.env`, each slot value is `steps.notify.outputs.slotN != '' && secrets[steps.notify.outputs.slotN] || ''`. Never `toJSON(secrets)`.
- `devbox.json` (the script `alert-notify-secrets`) comes from t8.
- `alert-poll.sh --notify-secrets`: same `ref`/fetch logic. When `$dir/scripts/cplat/alerts.py` lacks `notify-secrets`, print `notify secrets: platform <ref> has no notify (spec 257)` and exit 0. Otherwise `exec uv run --quiet "$dir/scripts/cplat/cplat.py" alerts notify-secrets --repo-dir .`. The default mode is unchanged.
- The files are plain (not `.jinja`): no Jinja escaping.

**Done when:** the workflow acceptance tests (slots, no whole secrets context, `continue-on-error`) pass, `tests/cplat/test_alerts_template.py` still passes, and `scripts/check-pinned-actions` (or the repo's pinned-actions check) is green.

## t7 — Alerts guide, domain model keys and changelog fragment

**Files:** docs/ALERTS.md, docs/DOMAIN-MODEL.md, site/scripts/sync-docs.mjs, docs/self-hosted-runners.md, docs/changelog.d/257-alerts-notify.added.md
**Covers:** AC-257.9
**Goal:** one guide for alerts (issues and notify) as the observability guide AC-257.9 names, plus the key table and the fragment.

**Implementation notes:**
- `docs/ALERTS.md`: how alerts become issues (short, links ADR-038), then `notify`: the keys, one example per target type (slack, teams workflow webhook, email with `smtps://` secret and `?from=`, webhook with its JSON body), the `/system:set --notify` plus `gh secret set` step, the no-duplicates rule (one message per change, keyed by signature; resolved only to targets that got the firing; the cap summary), dry run, and the failure lines table from design.md.
- `DOMAIN-MODEL.md` key table: a row `environments.<env>.observability` listing `ui`, `exportTo`, `headersSecret`, `alerts`, `rules`, `queryURL`, `querySecret`, `alertmanagerURL`, `notify`, and a row for `notify` items (`to`, `secret`, `severity`, `address`).
- `sync-docs.mjs`: a `PAGES` entry `{ src: 'docs/ALERTS.md', slug: 'guides/alerts', title: 'Alerts and notifications', label: 'Alerts', order: 8 }`.
- `self-hosted-runners.md`: link the guide from the alert-poll bullet.
- Fragment: one entry naming `notify`, the four targets, `/system:set --notify` and that only repos using `notify` need `/platform:update`.

**Done when:** the AC-257.9 doc tests pass and `devbox run quality` (Markdown links, check-docs) is green.

## t8 — Devbox script alert-notify-secrets for the gitops-app template

**Files:** templates/gitops-app/devbox.json
**Covers:** none (script change, runs before t6)
**Goal:** add the script `"alert-notify-secrets": "bash scripts/alert-poll.sh --notify-secrets"` to the template's devbox.json.

**Done when:** `devbox run validate` passes.
