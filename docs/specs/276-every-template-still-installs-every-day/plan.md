---
spec_id: 276-every-template-still-installs-every-day
shape: platform
spec_hash: d0862c536854
summary: Every template ships a devbox.lock of its default render; a daily unlocked install of every template files one issue per broken package; the weekly pin update refreshes the locks
tasks:
  - id: t1
    title: Add a devbox.lock of the default render to every template
    files: [templates/service-python/devbox.lock, templates/library-python/devbox.lock, templates/web-nextjs/devbox.lock, templates/system/devbox.lock, templates/cluster-gitops/devbox.lock, templates/service-java/devbox.lock, templates/library-java/devbox.lock, templates/service-go/devbox.lock, templates/service-typescript/devbox.lock, templates/library-typescript/devbox.lock, templates/service-dotnet/devbox.lock, templates/library-dotnet/devbox.lock]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: template-install.py selects templates, installs one fresh or locked and checks its lock
    files: [scripts/template-install.py, tests/cplat/test_template_install_internals.py]
    covers: [AC-276.1, AC-276.2, AC-276.3, AC-276.4, AC-276.5, AC-276.6, AC-276.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Install results become one issue per package, commented at most daily and when green again
    files: [scripts/template_install_issues.py, scripts/cplat/autoissue.py, tests/cplat/test_template_install_issues_internals.py]
    covers: [AC-276.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Daily, manual and pull request workflow template-install, docs and changelog
    files: [.github/workflows/template-install.yml, docs/templates.md, docs/changelog.d/276-every-template-still-installs-every-day.added.md]
    covers: [AC-276.1, AC-276.2, AC-276.3, AC-276.4, AC-276.7]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
  - id: t5
    title: The weekly pin update regenerates every template's lock in its pull request
    files: [scripts/bump_template_pins.py, .github/workflows/bump-template-pins.yml, tests/cplat/test_bump_template_pins.py]
    covers: [AC-276.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: /platform:update keeps the repo's own devbox.lock
    files: [scripts/cplat/update.py, tests/cplat/test_update_devbox_lock.py]
    covers: [AC-276.8]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 276 Every template still installs, checked every day

The contract (CLIs, result file, issue format, workflow shape) is in [design.md](design.md).

## t1 — Add a devbox.lock of the default render to every template

**Files:** templates/<t>/devbox.lock for all 12 templates
**Covers:** none (dependency task: lock files only, run before the acceptance tests)
**Goal:** every template holds the lock of its default render next to its `devbox.json[.jinja]`, so a new repo installs the locked commits (AC-276.5, AC-276.6 rest on these files).

**Implementation notes:**
- Per template: `copier copy ./templates/<t> <scratch>/<t> --defaults --trust --skip-tasks --data project_name=lock-<t>`, then `devbox install` in the render, then copy the rendered `devbox.lock` to `templates/<t>/devbox.lock`. Work under your home directory or `/private/tmp` on macOS (docs/templates.md, pitfalls).
- Never edit a lock by hand. Check each lock: one entry per package of the default render's `devbox.json`, `resolved` names a nixpkgs commit, `systems` holds `aarch64-darwin`, `x86_64-linux`, `aarch64-linux` (the two exceptions: design.md, `lock_problems`).
- The four templates with `_templates_suffix: ""` (service-python, library-python, system, cluster-gitops) render the lock through Jinja: confirm the rendered file equals the source.

**Done when:** the acceptance tests of AC-276.5 and AC-276.6 that read the rendered lock pass.

## t2 — template-install.py selects templates, installs one fresh or locked and checks its lock

**Files:** scripts/template-install.py, tests/cplat/test_template_install_internals.py
**Covers:** AC-276.1, AC-276.2, AC-276.3 (download retries), AC-276.4, AC-276.5, AC-276.6, AC-276.7 (locked mode)
**Goal:** the one script that renders a template and installs it, with lock removed (daily) or kept (pull request), and that writes the result file the report reads.

**Implementation notes:**
- Shape it like `scripts/template-image-scan.py`: uv script header (`pyyaml`), `argparse` subcommands `select` and `check`, exit codes 0/1/2, every external call (`copier`, `devbox`, `git diff`, `time.sleep`) through an injectable runner so tests never download.
- `select`: templates from `shapes.yml` (non-null `template`, file order); the pull request rules and the self paths as in the design.
- `check`: render, then `fresh` deletes the lock, `locked` runs `lock_problems`; `devbox install` with the `DOWNLOAD_ERRORS` retries (two more, 30 s and 90 s); on another failure the per-package isolation in scratch projects, `(combination)` when none fails alone.
- `locked`: after the install compare every entry's `resolved` with the lock before it.
- Probes: the `PROBES` table with prefix match for `jdk*` and `dotnet-sdk_*`, default `<name> --version`; one generated script run once with `devbox run -- bash <script>`, parsed from its `PROBE <name> <rc>` lines.
- Output: the `::error title=<t>: <name> does not install::...` annotation, the last 30 lines, the step summary; result file always written.
- `lock_problems(project)` exactly as in the design; reuse it in `locked` mode.

**Done when:** the acceptance tests of AC-276.1, AC-276.2, AC-276.4, AC-276.5 and AC-276.6 that call the script pass, and the AC-276.3 tests of the retry pass.

## t3 — Install results become one issue per package, commented at most daily and when green again

**Files:** scripts/template_install_issues.py, scripts/cplat/autoissue.py, tests/cplat/test_template_install_issues_internals.py
**Covers:** AC-276.3
**Goal:** after a daily run, exactly one open issue per broken package lists the templates it breaks; later red runs comment at most once a day; the first green run says it installs again.

**Implementation notes:**
- `autoissue.py`: add `install` to `KINDS`, `KIND_LABELS["install"] = ["bug"]` and to the `SIGNATURE_LINE` alternation; nothing else changes.
- `template_install_issues.py`: importable module with `report(results, tracker, repo, today) -> list[str]` and a `main()` CLI; puts `scripts/cplat` on `sys.path` like `bump_template_pins.py`.
- Use `GhTracker.open_issues(repo, ["auto-filed"])`, `comments`, `create`, `comment`, `edit`; never `autoissue.file`/`file_once`.
- Package name = the entry before `@`; signature `autoissue.signature("install", name)`; title, sections and comment markers (`**Still red on <date>**`, `**Installs again on <date>**`) as in the design.
- Green only when every template the issue names has a result file in this run.
- A `TrackerError` fails the CLI with exit 1 after printing what was done.

**Done when:** the AC-276.3 acceptance tests of filing, the daily limit and the green comment pass with a fake tracker, and the existing `tests/cplat/test_autoissue.py` and `test_238_filing.py` still pass.

## t4 — Daily, manual and pull request workflow template-install, docs and changelog

**Files:** .github/workflows/template-install.yml, docs/templates.md, docs/changelog.d/276-every-template-still-installs-every-day.added.md
**Covers:** AC-276.1, AC-276.2, AC-276.3, AC-276.4, AC-276.7
**Goal:** the scheduled run checks every template once a day on Linux without a cache and files issues; a pull request that changes a template's tools installs it from its lock.

**Implementation notes:**
- Jobs `decide`, `install` (matrix, `fail-fast: false`, name `install <template>`), `report` exactly as in the design; actions pinned by SHA (`python3 scripts/pin-actions.py --check`), least-privilege `permissions` per job, `actionlint` clean.
- devbox: `jetify-com/devbox-install-action@8c6a66ed6273138b1915457069de78cb52fe3bd7 # v0.15.0`, `enable-cache: false`, `project-path` at a directory created in a prior step holding `{"packages": []}`. No `actions/cache`.
- Run the scripts with `uv run scripts/template-install.py ...` and `uv run --with-requirements requirements-test.txt python scripts/template_install_issues.py ...`.
- The result artifact is uploaded with `if: always()` so a red job still reports.
- `docs/templates.md`: a `devbox.lock` row in the section 2 file table (generated, never hand-edited, from the default render); section 6 names the lock refresh and the daily `template-install` check with its issues.
- Changelog fragment (`added`): templates ship a `devbox.lock`, the daily install check, the weekly lock refresh.

**Done when:** the workflow-structure acceptance tests of AC-276.1 to AC-276.4 and AC-276.7 pass, and `python3 scripts/pin-actions.py --check`, actionlint and `python3 scripts/check-links.py` pass.

## t5 — The weekly pin update regenerates every template's lock in its pull request

**Files:** scripts/bump_template_pins.py, .github/workflows/bump-template-pins.yml, tests/cplat/test_bump_template_pins.py
**Covers:** AC-276.7
**Goal:** when the weekly update moves a pin or a floating tool moved upstream, the template's lock changes in the same pull request.

**Implementation notes:**
- `refresh_locks(templates_dir, copier, run=subprocess.run)` as in the design: render the defaults with the existing `render()`, delete the rendered lock, `devbox install`, copy back when `packages` differ, keep the old lock and add a note on failure.
- `main()`: after `bump_devbox` and `bump_pip_audit` (no template named); counts refreshed locks in `total`; skips with a note when `devbox` is missing.
- Workflow: a devbox-install-action step (same SHA, `enable-cache: false`, empty project path) before "Bump the pins"; the PR body says that `template-install` installs every changed template from its new lock. `git add -A templates` already stages the locks.
- Update the module docstring (spec 276 paragraph).

**Done when:** the AC-276.7 acceptance tests of the refresh pass with a fake runner, and the existing tests in `tests/cplat/test_bump_template_pins.py` still pass.

## t6 — /platform:update keeps the repo's own devbox.lock

**Files:** scripts/cplat/update.py, tests/cplat/test_update_devbox_lock.py
**Covers:** AC-276.8
**Goal:** an update never writes the template's lock into an existing repo; its own lock is refreshed by `devbox install` as today.

**Implementation notes:**
- Add `keep_repo_lock(repo, before)`; in `execute` read `repo/"devbox.lock"` bytes (or `None`) right before `run(cmd)` and call it right after, before `drop_new_project_owned_files`.
- With `before is None`, remove the `devbox.lock` copier wrote, so a repo without a lock stays without one.
- `refresh_devbox_lock` and its report lines stay unchanged.

**Done when:** the AC-276.8 acceptance test passes and the existing update tests (`tests/cplat/test_update*.py`) still pass.
