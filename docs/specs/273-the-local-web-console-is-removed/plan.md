---
spec_id: 273-the-local-web-console-is-removed
shape: platform
spec_hash: 845c4cd62985
summary: The notifier becomes cplat notify; cplat ui, cplat ui notify and cplat platform ui answer with one line and exit 2; the console package, its tests, guide, screenshots, site page and slash command go; notifications get docs/notifications.md; a new ADR supersedes ADR-055 and platform takes a major version
tasks:
  - id: t1
    title: cplat notify, and the removed names answered with exit 2
    files: [scripts/cplat/cplat.py, scripts/cplat/notify.py, scripts/cplat/ui.py, tests/cplat/test_ui_cli.py, tests/cplat/test_notify.py]
    covers: [AC-273.1, AC-273.2, AC-273.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Hints and wording in code name commands and docs/notifications.md, not the console
    files: [scripts/cplat/triage_act.py, tests/cplat/test_176_act.py, scripts/cplat/notify_config.py, scripts/cplat/unattended.py, scripts/cplat/dispatch_notify.py, scripts/cplat/stages.py, scripts/cplat/runlist.py, scripts/cplat/releases.py, scripts/cplat/engine_issue.py]
    covers: [AC-273.3, AC-273.6, AC-273.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Slash command, plugin version, ADR and breaking changelog fragment
    files: [plugins/platform/commands/ui.md, docs/rules/plugins/platform/commands/ui.yml, plugins/platform/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, plugins/component/commands/spec.md, tests/cplat/test_plugins_114.py, docs/adr/172-console-removed-no-server-no-ui.md, docs/adr/README.md, docs/adr/055-local-console-over-cplat-json.md, docs/changelog.d/273-local-console-removed.breaking.md, tests/cplat/test_174_plugin_deps.py]
    covers: [AC-273.4, AC-273.5, AC-273.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Delete the console package and its tests; move the JSON fixtures to needs_fixtures.py
    files: [scripts/cplat/console/__init__.py, scripts/cplat/console/actions.py, scripts/cplat/console/autonomy_page.py, scripts/cplat/console/board.py, scripts/cplat/console/glossary.py, scripts/cplat/console/guide.py, scripts/cplat/console/handoff.py, scripts/cplat/console/help.py, scripts/cplat/console/html.py, scripts/cplat/console/inbox.py, scripts/cplat/console/layout.py, scripts/cplat/console/mirror.py, scripts/cplat/console/palette.py, scripts/cplat/console/panels.py, scripts/cplat/console/preview.py, scripts/cplat/console/server.py, scripts/cplat/console/settings_page.py, scripts/cplat/console/sources.py, scripts/cplat/console/static/console.css, scripts/cplat/console/static/console.js, scripts/cplat/console/switcher.py, scripts/cplat/console/system_page.py, scripts/cplat/gitops.py, scripts/cplat/core.py, tests/cplat/needs_fixtures.py, tests/cplat/console_support.py, tests/cplat/conftest.py, tests/cplat/autonomy_support.py, tests/cplat/test_console_actions.py, tests/cplat/test_console_pages.py, tests/cplat/test_console_polish.py, tests/cplat/test_console_preview.py, tests/cplat/test_console_server.py, tests/cplat/test_console_static.py, tests/cplat/test_124_console.py, tests/cplat/test_196_console_panel.py, tests/cplat/test_243_console_banner.py, tests/cplat/test_122_action_inputs.py, tests/cplat/test_122_guide.py, tests/cplat/test_122_help.py, tests/cplat/test_122_views_b.py, tests/cplat/test_122_final_evidence.py, tests/cplat/test_122_producers_doctor.py, tests/cplat/test_124_final.py, tests/cplat/test_167_budget_inbox.py, tests/cplat/test_179_platform_notify.py, tests/cplat/test_notify.py, tests/cplat/test_notify_355.py, tests/cplat/test_stages.py, tests/cplat/test_ghe_host.py, tests/cplat/test_rate_limit_137.py, tests/cplat/test_192_stages.py, tests/cplat/test_1148_detached_python.py]
    covers: [AC-273.4, AC-273.7, AC-273.8]
    parallel_safe: false
    depends_on: [t1]
    done: true
  - id: t4
    title: docs/notifications.md replaces the console guide; docs, site and screenshots follow
    files: [docs/console.md, docs/img/console/board.jpg, docs/img/console/guide.jpg, docs/img/console/help.jpg, docs/img/console/how-it-works.jpg, docs/img/console/inbox.jpg, docs/img/console/new-or-ask.jpg, docs/img/console/run-panel.jpg, docs/img/console/system-change.jpg, docs/img/console/system.jpg, docs/img/console/tour.gif, docs/notifications.md, docs/media.yml, scripts/docs-identity-baseline.json, README.md, docs/QUICKSTART.md, docs/HOW-IT-WORKS.md, docs/GLOSSARY.md, docs/REVIEWING-A-SPEC.md, docs/autonomy.md, docs/ADOPTING.md, docs/dispatch.md, docs/img/sdlc-map.svg, docs/CHANGELOG.md, plugins/platform/README.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/redirects.mjs, site/src/styles/custom.css, site/src/content/docs/compare.md, tests/cplat/test_225_doc_look.py, tests/cplat/test_260_docs_structure.py]
    covers: [AC-273.4, AC-273.5, AC-273.6]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

Levels: t1, t3, t5 → t2 → t4. t2 needs t1 because `ui.py` imports `console`, and because both change `tests/cplat/test_notify.py`.
t4 needs t2 because `console/guide.py` and `test_122_guide.py` read `docs/console.md`, which t4 deletes. Contract, test
disposition and superseded criteria: [design.md](design.md).

## t1 — cplat notify, and the removed names answered with exit 2

**Files:** scripts/cplat/cplat.py, scripts/cplat/notify.py, scripts/cplat/ui.py, tests/cplat/test_ui_cli.py, tests/cplat/test_notify.py
**Covers:** AC-273.1, AC-273.2, AC-273.4
**Goal:** the notifier runs as `cplat notify` with the same options and state. `cplat ui …` and `cplat platform ui …` print the
one line of design.md "Removed names", exit 2 and import nothing. `ui.py` is gone.

**Implementation notes:**
- `cplat.py`:
  - add `"notify": "notify"` to `PLUMBING`
  - remove `"ui"` from `PLUMBING` and from `NOUNS["platform"]`
  - add a `REMOVED` handling in `_resolve`, before the `MOVED` and `PLUMBING` lookups:
    - `argv[:2] == ["ui", "notify"]` gets the notify line
    - `name == "ui"` gets the `cplat ui` line
    - `argv[:2] == ["platform", "ui"]` gets the `cplat platform ui` line

  Each prints to stderr and returns 2.
- `cplat.py` docstring: replace `cplat ui | cplat platform ui   the local console` with
  `cplat notify [--once | --loop] [--repo-dir DIR]   notifications and digests of a system (notify.yaml)`.
- `notify.py`:
  - `build_parser(prog="cplat notify", …)`; the module docstring names `cplat notify` and "the system's notifier"
  - the docstrings near lines 386 and 468 stop saying "console"
  - `CONSOLE_KINDS` becomes `NOTIFIER_KINDS` (same tuple, all three uses)
  - nothing else changes: `state_path`, `run_once`, `process` and the lock stay byte-identical in behaviour
- Delete `scripts/cplat/ui.py` and `tests/cplat/test_ui_cli.py`. The spec 273 acceptance tests replace the latter.
- `tests/cplat/test_notify.py`: `cplat.main(["ui", "notify", "--once", …])` becomes `cplat.main(["notify", "--once", …])`. Leave its
  `console_support` import to t2.

**Done when:** the AC-273.1 and AC-273.2 acceptance tests pass, and `devbox run test-fast -- tests/cplat/test_notify.py tests/cplat/test_dispatch_notify.py` passes.

## t3 — Hints and wording in code name commands and docs/notifications.md, not the console

**Files:** scripts/cplat/triage_act.py, tests/cplat/test_176_act.py, scripts/cplat/notify_config.py, scripts/cplat/unattended.py, scripts/cplat/dispatch_notify.py, scripts/cplat/stages.py, scripts/cplat/runlist.py, scripts/cplat/releases.py, scripts/cplat/engine_issue.py
**Covers:** AC-273.3, AC-273.6, AC-273.8
**Goal:** every hint a person sees names a command or `docs/notifications.md`. The dispatcher's notification split is described as
"the system's notifier". No behaviour changes.

**Implementation notes:**
- `triage_act.FIX_POINTER = "(cplat dispatch status, or cplat next)"`. Update the pinned string in `tests/cplat/test_176_act.py` (line ~172).
- `notify_config.HINT = "see docs/notifications.md"`. The unknown-channel error becomes
  `unknown channel (one of github, slack, email, desktop)`: the key name is still in the message, so test_notify's `console` case passes.
- `unattended._notify_row`: the fix text of design.md "Hints".
- `dispatch_notify` module docstring: "leaves the first four to the system's notifier (`cplat notify`)". `KINDS`, `SYSTEM_KINDS`
  and the routing stay the same (AC-273.3 is a guard).
- Docstrings only: `stages.py` (the vocabulary of `cplat next` and `cplat runs --json`), `runlist.py` line 1 ("the run list"),
  `releases.py` (`cplat needs` uses it), `engine_issue.py` (`needs` reads with it). Do not change the `runlist` cache path.

**Done when:** the AC-273.3, AC-273.6 (hints) and AC-273.8 acceptance tests pass, and
`devbox run test-fast -- tests/cplat/test_176_act.py tests/cplat/test_unattended.py tests/cplat/test_dispatch_notify.py tests/cplat/test_notify.py` passes.

## t5 — Slash command, plugin version, ADR and breaking changelog fragment

**Files:** plugins/platform/commands/ui.md, docs/rules/plugins/platform/commands/ui.yml, plugins/platform/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, plugins/component/commands/spec.md, tests/cplat/test_plugins_114.py, docs/adr/172-console-removed-no-server-no-ui.md, docs/adr/README.md, docs/adr/055-local-console-over-cplat-json.md, docs/changelog.d/273-local-console-removed.breaking.md
**Covers:** AC-273.4, AC-273.5, AC-273.9
**Goal:** `/platform:ui` is gone with its rule file. `platform` takes a new major version in both manifests. A new ADR supersedes
ADR-055, and a `breaking` fragment says what replaces the three names.

**Implementation notes:**
- Delete `plugins/platform/commands/ui.md` and `docs/rules/plugins/platform/commands/ui.yml`.
- `platform` version `1.10.2` → `2.0.0` in `plugins/platform/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.
  If main already carries a 2.x for 6.0, keep that major and bump its minor instead. Descriptions already omit `/platform:ui`.
- `plugins/component/commands/spec.md` step 3: drop the sentence about a console review comment ("A console review comment
  ("Request changes") in the request → … `--body-file <file>`."). Keep `cplat spec review <id> --comments --json`. Run
  `cplat platform rules check`: the change only removes words.
- `tests/cplat/test_plugins_114.py`: `WORKING["platform"]` without `"ui"`; the count 48 → 47, with "spec 273: minus /platform:ui"
  added to the comment.
- ADR: run `cplat adr add console-removed-no-server-no-ui --decision "sdlc-foundry ships no server and no UI: the local console is removed in 6.0, the notifier is cplat notify, and a UI belongs to a separate project over the public JSON outputs (spec 263)"`.
  The file list names `171-…`. If `cplat adr add` hands out another number, use that file and say so in the task report.
  Fill in its MADR sections:
  - Context: unused, never reviewed, frozen since 2026-11-14, a local HTTP server that starts `cplat headless`
  - Decision
  - Consequences: `cplat notify`; `cplat next` and `cplat needs`; JSON outputs unchanged
  - **Supersedes:** ADR-055

  Do not link `docs/notifications.md` (t4 creates it). Use a code span.
- ADR-055: its status line becomes `**Status:** Superseded by [ADR-172](172-console-removed-no-server-no-ui.md) (spec 273)`, with the
  real number. Its index row in `docs/adr/README.md` ends with `(superseded by 171)`.
- Fragment `docs/changelog.d/273-local-console-removed.breaking.md`, one paragraph in the README's style:
  - a bold summary "The local web console is removed (spec 273)."
  - `/platform:ui`, `cplat ui` and `cplat platform ui` are gone, and `cplat next` and `cplat needs` show what waits
  - `cplat ui notify` is now `cplat notify`, with the same options and state
  - **Action:** change the cron or launchd line to `cplat notify --once --repo-dir <clone>`, update the plugins
    (`/plugin marketplace update`), and optionally delete `~/.local/state/sdlc-foundry/console/`

  Code spans only: no relative links to pages t4 creates.

**Done when:** the AC-273.9 acceptance tests pass, along with the AC-273.4 and AC-273.5 checks for the slash command and the plugin
texts. `cplat platform rules check`, `devbox run validate` and `devbox run test-fast -- tests/cplat/test_plugins_114.py` pass.

## t2 — Delete the console package and its tests; move the JSON fixtures to needs_fixtures.py

**Files:** scripts/cplat/console/__init__.py, scripts/cplat/console/actions.py, scripts/cplat/console/autonomy_page.py, scripts/cplat/console/board.py, scripts/cplat/console/glossary.py, scripts/cplat/console/guide.py, scripts/cplat/console/handoff.py, scripts/cplat/console/help.py, scripts/cplat/console/html.py, scripts/cplat/console/inbox.py, scripts/cplat/console/layout.py, scripts/cplat/console/mirror.py, scripts/cplat/console/palette.py, scripts/cplat/console/panels.py, scripts/cplat/console/preview.py, scripts/cplat/console/server.py, scripts/cplat/console/settings_page.py, scripts/cplat/console/sources.py, scripts/cplat/console/static/console.css, scripts/cplat/console/static/console.js, scripts/cplat/console/switcher.py, scripts/cplat/console/system_page.py, scripts/cplat/gitops.py, scripts/cplat/core.py, tests/cplat/needs_fixtures.py, tests/cplat/console_support.py, tests/cplat/conftest.py, tests/cplat/autonomy_support.py, tests/cplat/test_console_actions.py, tests/cplat/test_console_pages.py, tests/cplat/test_console_polish.py, tests/cplat/test_console_preview.py, tests/cplat/test_console_server.py, tests/cplat/test_console_static.py, tests/cplat/test_124_console.py, tests/cplat/test_196_console_panel.py, tests/cplat/test_243_console_banner.py, tests/cplat/test_122_action_inputs.py, tests/cplat/test_122_guide.py, tests/cplat/test_122_help.py, tests/cplat/test_122_views_b.py, tests/cplat/test_122_final_evidence.py, tests/cplat/test_122_producers_doctor.py, tests/cplat/test_124_final.py, tests/cplat/test_167_budget_inbox.py, tests/cplat/test_179_platform_notify.py, tests/cplat/test_notify.py, tests/cplat/test_notify_355.py, tests/cplat/test_stages.py, tests/cplat/test_ghe_host.py, tests/cplat/test_rate_limit_137.py, tests/cplat/test_192_stages.py, tests/cplat/test_1148_detached_python.py
**Covers:** AC-273.4, AC-273.7, AC-273.8
**Goal:** no file of `scripts/cplat/console/` exists and no code or test imports it. Every check of the notifier, the JSON producers
and the stage vocabulary still runs (design.md "Tests").

**Implementation notes:**
- Create `tests/cplat/needs_fixtures.py` (not collected: no `test_` prefix). It holds `STAGES`, `model_json`, `cell`,
  `status_json`, `need`, `needs_json`, `run_row`, `runs_json`, `spec_row`, `specs_json`, `doctor_json` and `default_sources`, copied
  unchanged from `console_support.py`, with a docstring that names spec 122's design as the JSON contract.
- Delete `console_support.py` and the 13 console-only test files of the list (design.md "Tests", Deleted).
- `conftest.py`: drop the `console_support` import line. `autonomy_support.py`: drop `engine_run_row` and `console_data`.
- Trim the mixed files with the rule in design.md "Tests": a function that imports `console`, uses the `console`/`cons` fixture or
  imports from `test_124_console`/`test_console_actions` goes. Other functions stay and import from `needs_fixtures`.
  In `test_ghe_host.py`, only the four `console.*` lines go, and both tests keep their other asserts.
- `test_1148_detached_python.py`: the expected set drops `console/actions.py` and `console/switcher.py`.
- `test_192_stages.py`: drop `test_console_shows_the_same_texts` and `test_console_how_it_works_mentions_release`.
- `core.py`: the secondary-rate-limit hint of design.md "Hints". In `test_rate_limit_137.py`, assert
  `"another session's CI waits" in hint` and drop `test_the_console_reads_nothing_while_idle_…`.
- Delete the 22 files of `scripts/cplat/console/` and `gitops.scratch_tree` (its only caller was `console/preview.py`).
- Keep `tests/cplat/test_status_console.py` unchanged (design.md, departure from A3), and change no producer of a `--json` output (AC-273.7).
- Check: no `console` import is left in `scripts/` or `tests/`. Search for `from console`, `import console` and `console_support`.

**Done when:** the AC-273.4 (code part), AC-273.7 and AC-273.8 acceptance tests pass, and `devbox run test-fast` passes. A
`--full` run is right here, because many test files change.

## t4 — docs/notifications.md replaces the console guide; docs, site and screenshots follow

**Files:** docs/console.md, docs/img/console/board.jpg, docs/img/console/guide.jpg, docs/img/console/help.jpg, docs/img/console/how-it-works.jpg, docs/img/console/inbox.jpg, docs/img/console/new-or-ask.jpg, docs/img/console/run-panel.jpg, docs/img/console/system-change.jpg, docs/img/console/system.jpg, docs/img/console/tour.gif, docs/notifications.md, docs/media.yml, scripts/docs-identity-baseline.json, README.md, docs/QUICKSTART.md, docs/HOW-IT-WORKS.md, docs/GLOSSARY.md, docs/REVIEWING-A-SPEC.md, docs/autonomy.md, docs/ADOPTING.md, docs/dispatch.md, docs/img/sdlc-map.svg, docs/CHANGELOG.md, plugins/platform/README.md, site/scripts/sync-docs.mjs, site/astro.config.mjs, site/redirects.mjs, site/src/styles/custom.css, site/src/content/docs/compare.md, tests/cplat/test_225_doc_look.py, tests/cplat/test_260_docs_structure.py
**Covers:** AC-273.4, AC-273.5, AC-273.6
**Goal:** the console guide, its screenshots, media entries and site page are gone. `docs/notifications.md` holds the
notifications text and the `cplat notify --once` schedule. No reader page outside the changelog, the ADRs and the finished specs names
`/platform:ui` or `cplat ui`.

**Implementation notes:**
- Write `docs/notifications.md` as design.md "Docs and site" lists. Take the text from the console guide's Notifications section, without
  "Menu → Settings" and "its card leaves the Inbox". Write it in the style guide's plain voice. It needs a `<!-- sample: … -->` marker on
  every fence, with `<placeholder>` in a shell illustration. It must not contain `cplat runs`, `cplat status` or "addon".
- Delete `docs/console.md` and the 10 files of `docs/img/console/`. Remove the nine console entries and the console comment from
  `docs/media.yml`. In `scripts/docs-identity-baseline.json`, swap `docs/console.md` for `"docs/notifications.md": 0`.
- Site:
  - `sync-docs.mjs`: the console entry becomes `{ src: 'docs/notifications.md', slug: 'guides/notifications', title: 'Notifications', order: 3 }`
  - `astro.config.mjs` group Tools: `{ label: 'Notifications', slug: 'guides/notifications' }` in place of the console item
  - `redirects.mjs`: add `'guides/console': 'guides/notifications'`
  - `custom.css`: drop the `/img/console/` screenshot rule
  - `compare.md`: drop "with an optional local console" and its link
  - `site/tests/urls-before.txt` stays unchanged
- Mentions:
  - `README.md` row 82: the guide row becomes `[Notifications](docs/notifications.md)` with "`cplat notify`: which event reaches you
    on GitHub, desktop, Slack or email"
  - `QUICKSTART.md` 181: what waits is shown by `/platform:next` (`cplat next`), and the notifications guide is linked
  - `HOW-IT-WORKS.md` 22 and `GLOSSARY.md` 73: "in `cplat needs` and through the notifications you chose (link `notifications.md`)"
  - `REVIEWING-A-SPEC.md` 43: drop the console sentence
  - `autonomy.md` lines 5, 80, 96, 114, 118 and 122: name `cplat needs`, `/system:autonomy show` or `/system:autonomy approve`
    instead of the console, and drop the console anchor link
  - `ADOPTING.md` 163: drop `/platform:ui`
  - `dispatch.md` 224 and 280: link `notifications.md`; line 280 says "the system's notifier (`cplat notify`) notifies `approve`, …"
  - `sdlc-map.svg`: "Escalations reach you in `cplat needs` and as notifications"
  - `plugins/platform/README.md`: drop the `/platform:ui` row
- `docs/CHANGELOG.md` (the 5.x entry, line ~1770): the relative `[guide](console.md)` link becomes the permalink of design.md, using
  the newest v5 tag from `git tag -l 'v5.*' --sort=-v:refname`. Change no other released text.
- `docs/BASELINES.md` and the vision page keep their history. They do not name the commands.
- Tests: in `test_225_doc_look.py`, drop `test_console_screenshots_stay_and_are_listed_ac_225_12`. In `test_260_docs_structure.py`, the
  Tools pin becomes `["guides/notifications", "guides/live-usage"]`.

**Done when:** the AC-273.4 (docs and site part), AC-273.5 and AC-273.6 acceptance tests pass. `scripts/check-docs.py`,
`scripts/check-links.py` and `cplat platform rules check` pass. `devbox run test-fast -- tests/cplat/test_225_doc_look.py tests/cplat/test_260_docs_structure.py tests/cplat/test_plugins_114.py tests/cplat/test_225_doc_samples.py`
passes, and `cd site && npm ci && npm run build` succeeds (check-dist keeps `/sdlc-foundry/guides/console/` as a redirect).
