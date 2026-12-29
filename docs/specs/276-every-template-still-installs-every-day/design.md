# Design — 276 Every template still installs, checked every day

## Decisions

- **Each template ships its own `devbox.lock`** next to its `devbox.json[.jinja]`, generated from the default render (A3). It is a plain file, not `.jinja`: the lock of a default render is the same for every project, and the templates with `_templates_suffix: ""` render it unchanged (a lock holds no `{{`, `{%` or `{#`). The bootstrap `_tasks` already run `devbox install`; with the lock present devbox installs the locked commits (AC-276.5). An answer that renames a package (`python_version: "3.13"`, `java_version`, `dotnet_major`, `node_major`, `go_version`) leaves one `devbox.json` entry the lock does not hold: devbox resolves only that one live, keeps every other locked entry and drops the stale one on that first install (AC-276.6). No render-time filtering, so no Jinja in the lock and no second resolver. ADR: to be created with `cplat adr add templates-ship-a-devbox-lock --decision "Every template ships a devbox.lock of its default render; a daily unlocked install check and the weekly pin update keep it moving"` (see report).
- **The lock records every platform.** devbox writes the resolved nixpkgs commit (`resolved: github:NixOS/nixpkgs/<commit>#<attr>`) and a `systems` entry per platform from its search service, so a lock generated on one machine covers macOS arm64 and Linux x86_64/arm64. The lock check requires `aarch64-darwin`, `x86_64-linux` and `aarch64-linux` in every entry (AC-276.5).
- **`/platform:update` never takes the template's lock** (AC-276.8). `cplat update-service` runs `copier copy --overwrite`, which would write the template's file over the repo's. The update snapshots the repo's `devbox.lock` before copier runs and puts it back afterwards (or removes the template's file when the repo had none, as today); `refresh_devbox_lock` then refreshes the repo's own lock as before. Done in `update.py`, not with `_skip_if_exists` in twelve `copier.yml` files, so a new template is guarded without a change.
- **One script, two modes.** `scripts/template-install.py` renders a template and installs it: `fresh` (lock removed, the daily check, AC-276.1) and `locked` (lock kept, the pull request check, AC-276.7). One code path, so the daily check and the PR check cannot drift. Hyphenated and run with `uv run`, like `scripts/template-image-scan.py`.
- **The failing package is found by isolation, not by parsing devbox's error text.** When `devbox install` fails for a reason other than a download, each package of the rendered `devbox.json` is installed alone in a scratch project (same mode); the ones that fail are named. The Nix store of the job keeps what already built, so this costs little and only on failure. When none fails alone, the package is reported as `(combination)`. A probe that fails names its own package.
- **Downloads are retried, builds are not.** A failed `devbox install` whose output matches a download pattern is run twice more (30 s, then 90 s later); a build failure is red at once, since Nix would rebuild the same broken derivation (AC-276.3).
- **Issues are filed by a separate report job**, from the result files of the install jobs, only on `schedule` and `workflow_dispatch`. A pull request run never files. It reuses `autoissue`'s `GhTracker`, `render` and `signature` with a new kind `install` (labels `bug` + the base `triage`, `auto-filed`), but not `autoissue.file`, whose +1 on every call would break "at most once a day" and which has no green comment. A GitHub error fails the report job, so a lost filing is visible (the problem this spec fixes is silence).
- **One issue per package name**, the `devbox.json` entry before `@` (`pip-audit`, `jdk21`, `python`): a broken tool stays one issue across version bumps and templates. The signature is `autoissue.signature("install", <name>)`.
- **The template list comes from `shapes.yml`** (every shape with a non-null `template`), read by `select`, so a new template is checked with no workflow change (AC-276.4).
- **The weekly pin update regenerates every lock from scratch** after bumping the pins: a moved pin and a floating `@latest` both land in that template's lock in the same pull request (AC-276.7). A template whose fresh install fails keeps its old lock and the PR body names it. The PR's `template-install` run installs every changed template from its new lock.
- **No cache in the daily check:** `jetify-com/devbox-install-action` (the SHA the templates use, v0.15.0) with `enable-cache: false`, pointed at an empty `devbox.json` so it installs only Nix and devbox; no `actions/cache` step.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/<t>/devbox.lock` (12) | the locked tool sources of the default render | new |
| `scripts/template-install.py` | `select`, `check` (render, install, isolate, probe, result file), `lock_problems` | new |
| `scripts/template_install_issues.py` | turns result files into issues and comments | new |
| `scripts/cplat/autoissue.py` | kind `install` in `KINDS`, `KIND_LABELS`, `SIGNATURE_LINE` | changed |
| `.github/workflows/template-install.yml` | daily, manual and pull request runs | new |
| `scripts/bump_template_pins.py` | `refresh_locks` after the pin bumps | changed |
| `.github/workflows/bump-template-pins.yml` | installs devbox for `refresh_locks`; PR body names the locks | changed |
| `scripts/cplat/update.py` | keeps the repo's `devbox.lock` across copier | changed |
| `docs/templates.md` | the lock row in the file table; section 6 names locks and the daily check | changed |

## Contract

### `scripts/template-install.py`

```
uv run scripts/template-install.py select --event <github event name> [--base <sha>]
uv run scripts/template-install.py check --template <t> --mode fresh|locked --out <result.json> [--work <dir>]
```

`select` prints three `key=value` lines for `$GITHUB_OUTPUT`:

```
templates=["service-python", ...]   # JSON list, shapes.yml order
mode=fresh|locked
any=true|false
```

- `schedule`, `workflow_dispatch`: every shape in `shapes.yml` whose `template` is not null; `mode=fresh`.
- `pull_request`: `mode=locked`. All templates when `scripts/template-install.py`, `scripts/template_install_issues.py` or `.github/workflows/template-install.yml` changed (against `--base`); otherwise each template with a changed `templates/<t>/devbox.json`, `devbox.json.jinja`, `devbox.lock` or `copier.yml`. `any=false` when the list is empty.

`check` steps, in order:

1. Render: `copier copy ./templates/<t> <work>/<t> --defaults --trust --skip-tasks --data project_name=install-<t>` (copier from `uvx copier`). A failed render is stage `render`, package `(setup)`.
2. `fresh`: delete `<work>/<t>/devbox.lock`. `locked`: run `lock_problems(<work>/<t>)`; any problem is stage `lock`, package `(lock)`, and stops here.
3. `devbox install` in the rendered directory (timeout 30 min). On a download error (pattern list `DOWNLOAD_ERRORS`, at least: `unable to download`, `Could not resolve host`, `HTTP error 5\d\d`, `Connection reset`, `timed out`, `curl: \(\d+\)`, `error: cannot connect`) up to two more attempts after 30 s and 90 s. Still failing: isolation (above), stage `install`.
4. `locked` only: the `resolved` value of every lock entry is unchanged after the install, else stage `lock`, package = each moved entry's name ("installs from the new lock").
5. Probes: one shell script runs every package's probe and prints `PROBE <name> <exit code>`; it runs once as `devbox run -- bash <script>`. A non-zero code is stage `probe` for that package, with the probe's output as error.

Probe table (`PROBES`, by package name before `@`; a name ending in a version such as `jdk21` or `dotnet-sdk_10` matches by prefix); any other package runs `<name> --version`:

| Package | Probe |
|---|---|
| `python` | `python --version` |
| `jdk*` | `java -version` |
| `maven` | `mvn -v` |
| `nodejs` | `node --version` |
| `dotnet-sdk_*` | `dotnet --version` |
| `go` | `go version` |
| `golangci-lint` | `golangci-lint version` |
| `gotools` | `goimports -l .` |
| `govulncheck` | `govulncheck -version` |
| `kustomize` | `kustomize version` |
| `kubeconform` | `kubeconform -v` |
| `kyverno` | `kyverno version` |
| `k3d` | `k3d version` |
| `kubectl` | `kubectl version --client` |
| `k9s` | `k9s version --short` |

Output and exit code (AC-276.2): green prints `<t>: installs (<n> packages, mode <mode>)` and exits 0. Red prints, per failing package, one GitHub annotation `::error title=<t>: <name> does not install::<stage>: <last line>`, then the last 30 lines of its error, appends the same to `$GITHUB_STEP_SUMMARY` when set, and exits 1. Exit 2 is a usage error. The result file is always written, also when red.

Result file (`--out`), the input of the report:

```json
{
  "template": "service-python",
  "mode": "fresh",
  "ok": false,
  "packages": [
    {"name": "pip-audit", "entry": "pip-audit@2.10.1", "ok": false, "stage": "install", "attempts": 1,
     "error": "<last 30 lines>"}
  ],
  "run_url": "https://github.com/<owner>/<repo>/actions/runs/<id>"
}
```

`packages` lists every package of the rendered `devbox.json` (`ok: true` with empty `error` and `stage` for good ones) plus a pseudo-package `(setup)`, `(lock)` or `(combination)` when one applies. `run_url` is built from `GITHUB_SERVER_URL`, `GITHUB_REPOSITORY`, `GITHUB_RUN_ID` (empty outside Actions).

`lock_problems(project: Path) -> list[str]` (AC-276.5): empty when `devbox.lock` exists, parses, holds an entry for every `devbox.json` package and no other, every entry's `resolved` names a 40-hex nixpkgs commit, and every entry has `systems` for `aarch64-darwin`, `x86_64-linux` and `aarch64-linux`. Each problem is one line naming the entry. Two things are no problem, seen in the locks devbox 0.19 writes: its own entry `github:NixOS/nixpkgs/…`, which every lock holds, and a `jdk*` entry without `aarch64-darwin`. The search service does not list the macOS build of that commit, but devbox installs it from the locked commit (checked on macOS arm64, 2026-12-29).

### `scripts/template_install_issues.py`

```
uv run --with-requirements requirements-test.txt python scripts/template_install_issues.py --results <dir> [--repo ika100/sdlc-foundry] [--today YYYY-MM-DD]
```

Reads every `*.json` result file under `<dir>` (recursively, as `actions/download-artifact` lays them out). `report(results, tracker, repo, today) -> list[str]` holds the logic; the CLI wires `autoissue.GhTracker()`. Prints one line per action, exits 1 on a GitHub error, else 0.

- **Red package** (`ok: false` in at least one result): its open issue is the oldest open issue whose body has `Signature: install:<hash>` for the name.
  - None open: create it. Title `[auto] template install: <name> does not install`; labels `bug`, `triage`, `auto-filed`; body from `autoissue.render` with sections `Package` (`- package: \`<name>\``, the failing entries), `Templates` (one line per template: `- <template>: <stage>`), the evidence = the first failing template's error, `Run` = run URL, and the `Signature:` line.
  - Open: when its `Templates` section differs from today's list, edit the body to today's list. Comment `**Still red on <today>**` with the templates and the run URL, unless the issue was created on `<today>` or a comment starting `**Still red on <today>**` exists.
- **Green package**: every open `auto-filed` issue with a `Signature: install:` line whose package is not red this run, when each template its `Templates` section names has a result file in this run (a cancelled job proves nothing): comment `**Installs again on <today>**` with the run URL, unless its last `**Still red on` / `**Installs again on` comment already is a green one. The issue stays open; a person closes it (A2).
- A red run after a green comment comments red again (the daily limit counts red comments only).

### `.github/workflows/template-install.yml`

- Triggers: `schedule` (`cron: '41 2 * * *'`, A1), `workflow_dispatch`, `pull_request` (no paths filter; `select` limits it). `permissions: contents: read`; concurrency per PR or ref, cancelling only pull request runs.
- `decide` job: checkout with `fetch-depth: 0`, `select`.
- `install` job: name `install ${{ matrix.template }}`, `needs: decide`, `if: any == 'true'`, `strategy.fail-fast: false`, matrix from `templates`, `timeout-minutes: 60`, `ubuntu-latest`. Steps: checkout, setup-uv, devbox-install-action (`enable-cache: false`, `project-path` = a directory holding `{"packages": []}`), `check --mode <mode>`, then `actions/upload-artifact` of the result file as `install-<template>` with `if: always()`.
- `report` job: `needs: install`, `if: always() && github.event_name != 'pull_request' && needs.decide.outputs.any == 'true'`, `permissions: issues: write, contents: read`, downloads every `install-*` artifact and runs `template_install_issues.py` with `GH_TOKEN: github.token`.

### `scripts/bump_template_pins.py`

`refresh_locks(templates_dir: Path, copier: list[str], run=subprocess.run) -> tuple[list[str], list[str]]` (changes, notes): for every `templates/*/devbox.json*`, render the defaults (`render()`), delete the rendered lock, `devbox install`; on success copy the rendered `devbox.lock` to `templates/<t>/devbox.lock` when its `packages` differ from the committed one; on failure keep the old lock and note `<t>: devbox install failed, kept the old lock: <last line>`. `main()` runs it after `bump_devbox` and `bump_pip_audit` when no template is named, and prints `devbox locks: <n> refreshed` with one line per template; without `devbox` on the PATH it notes `skipped, devbox is not installed`.

### `scripts/cplat/update.py`

```python
def keep_repo_lock(repo: Path, before: bytes | None) -> None:
    """AC-276.8: put the repo's devbox.lock back after copier; without one before, remove the template's."""
```

`execute` reads `before` right before `run(cmd)` and calls `keep_repo_lock` right after it (before `drop_new_project_owned_files`); the rollback path is unchanged.
