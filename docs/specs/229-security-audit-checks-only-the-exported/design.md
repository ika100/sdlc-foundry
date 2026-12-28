# Design — 229 Security audit checks only the exported lock file

## Decisions

- Java and .NET scan a **staging directory** that holds only the git-tracked dependency files, copied with their paths (`git ls-files -z` then copy into `mktemp -d`), never `.`: an untracked venv, `node_modules` or `site-packages` cannot be scanned because it is not there (A2, AC-229.4). Skip patterns were rejected by A2. trivy still runs with the repo root as its working directory, so `.trivyignore` keeps applying, and its report's `Target` paths are the same relative paths as before.
- Java's lock file is `pom.xml`: Maven has no lock file, and `pom.xml` is the resolved record `deps-bump` already edits. "Out of date with its manifest" therefore has no Java case. The Java checks are: `pom.xml` is missing or not tracked, and `mvn dependency:resolve` fails.
- The Java `audit` recipe moves from `devbox.json` into `scripts/deps.sh audit`, like Python and .NET, so the lock check and staging live in one platform-owned script. The `NVD_API_KEY` branch stays unchanged inside it (non-goal), after the `pom.xml` read check.
- .NET checks freshness with `dotnet restore --locked-mode`, the same command its `install` recipe, Dockerfile and publish already use. It fails when a `packages.lock.json` no longer matches the project files. Only `**/packages.lock.json` is staged. `Directory.Packages.props` is left out, because it declares versions but does not lock them.
- Python uses `uv export --locked` instead of `--frozen`, because `--frozen` exports a stale lock without complaint. It also checks first that `uv.lock` exists, so the message names the file. `deps-findings` now stops on an export failure instead of hiding it behind `|| true` and "no valid JSON report".
- cplat checks lock membership only for the shapes whose recipe scans with trivy or pip-audit: `service-python`, `library-python`, `service-java`, `library-java`, `service-dotnet` and `library-dotnet`. `pnpm audit` and `govulncheck` read the lock or the module graph by construction (non-goal), so for those shapes `outside_lock` returns `[]`.
- For Java, cplat cannot read a lock file. A finding is "outside the lock" when its package is not a Maven coordinate `<groupId>:<artifactId>` (the form `deps-bump` accepts). A pip or npm package from a stray environment never has that form, and that leak is the one AC-229.4 is about.
- A foreign finding is an error, not an escalation (A3). It is the `OutsideLock` subclass of `PlatformError`, so cplat prints it and exits 1. `patch` re-raises it from its post-round re-check, where other `PlatformError`s are swallowed, so the round's bumps are reverted and no `ESCALATE` decision is printed.
- ADR: the rule "a dependency audit reads only the git-tracked lock files, and cplat rejects findings outside them" outlives this spec. It is created with `cplat adr add audit-reads-only-the-lock` (see the report).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/{service,library}-python/scripts/deps.sh` | `export_lock`: `uv.lock` exists, `uv export --locked`, error line on failure | changed |
| `templates/{service,library}-java/scripts/deps.sh` | `audit` (new subcommand), `findings`: read check, resolve, staging dir, trivy on the staging dir | changed |
| `templates/{service,library}-java/devbox.json.jinja` | `"audit": "bash scripts/deps.sh audit"` | changed |
| `templates/{service,library}-dotnet/scripts/deps.sh` | `audit`, `findings`: read check, `dotnet restore --locked-mode`, staging dir | changed |
| `scripts/cplat/deps_parse.py` | `outside_lock(shape, repo, findings)` | new function |
| `scripts/cplat/deps.py` | `OutsideLock`; check in `findings()`; re-raise in `_cmd_patch` | changed |

## Contract

### Recipe failure line (AC-229.5)

When the lock cannot be read or exported, `devbox run audit` and `devbox run deps-findings` exit **1**, run no scanner, and write no report. The **last line of stderr** is exactly one of the lines below; `<recipe>` is `audit` or `deps-findings`. The failing tool's own output may come before it. cplat's `_last_line` relays this line as `deps-findings failed: <line>`.

| Shape | Case | Last stderr line |
|---|---|---|
| Python | `uv.lock` absent | `<recipe>: uv.lock: read failed (missing)` |
| Python | `uv export --locked` fails (stale or unparsable) | `<recipe>: uv.lock: uv export --locked failed (out of date with pyproject.toml, or unreadable)` |
| Java | `pom.xml` absent or untracked | `<recipe>: pom.xml: read failed (missing or not tracked by git)` |
| Java | `mvn -B -q dependency:resolve` fails | `<recipe>: pom.xml: mvn dependency:resolve failed` |
| .NET | no tracked `packages.lock.json` | `<recipe>: packages.lock.json: read failed (none tracked by git)` |
| .NET | `dotnet restore --locked-mode` fails | `<recipe>: packages.lock.json: dotnet restore --locked-mode failed (out of date with the project files)` |

Each line matches `^(audit|deps-findings): (uv\.lock|pom\.xml|packages\.lock\.json): .+ failed( \(.+\))?$`. There is no fallback to another source (A4).

### Scan scope (AC-229.4)

```
stage_tracked <pathspec>...   # mktemp -d; git ls-files -z -- <pathspec>... | copy each to $stage/<path>; trap rm -rf
Java  pathspecs: pom.xml ':(glob)**/pom.xml'
.NET  pathspecs: ':(glob)**/packages.lock.json'   (paths under bin/ or obj/ dropped)
audit:    trivy fs <same flags as today> "$stage"
findings: trivy fs <same flags as today> --format json --output "$out" "$stage"
```

Gate thresholds, the Java `--offline-scan` flag and the exit codes stay as they are: exit 0 with no finding, exit 1 on a HIGH or CRITICAL finding. Without `NVD_API_KEY`, Java runs `mvn -B -q dependency:resolve` in the repo before staging, which fills `~/.m2`, the local repository trivy resolves the poms from.

### cplat (AC-229.6)

```python
# deps_parse.py
def outside_lock(shape: str, repo: Path, findings: list[Finding]) -> list[str]:
    """Sorted, de-duplicated packages of `findings` that the repo's lock does not hold; [] when findings is [] or the shape is not checked.
    python: names of every [[package]] in uv.lock, compared PEP 503-normalised
    dotnet: keys of dependencies.<tfm> in every dep_files() packages.lock.json, compared case-insensitively
    java:   a package outside the lock is one not matching ^[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+$
    Raises PlatformError("deps-findings failed: <lock file> cannot be read", hint=...) when a needed lock is missing or unparsable."""

# deps.py
class OutsideLock(PlatformError): ...
LOCK_HINT = "run /platform:update: it brings the audit recipes that read only the lock file"
```

`findings()` calls `outside_lock` on the parsed findings, before `group`. When the list is not empty it raises `OutsideLock(f"deps-findings failed: {pkgs[0]} is not in the lock file; the audit read more than the lock", hint=LOCK_HINT)`.

| Caller | Output | Exit | Side effects |
|---|---|---|---|
| `cplat deps findings [--json]` | stderr `ERROR: deps-findings failed: <package> is not in the lock file; the audit read more than the lock` + `  fix: run /platform:update: …` | 1 | none |
| `cplat deps patch` (first read) | same | 1 | no `deps-bump` call, no commit, no `ESCALATE`, round state unchanged |
| `cplat deps patch` (re-check after a round) | same | 1 | the round's commits reverted exactly (`_revert`); no `ESCALATE` |

### Update path (AC-229.7)

`deps.sh` is not in any `_skip_if_exists`, and `/platform:update` merges the template's `devbox.json` recipes (`update.py`, "MERGE devbox.json"). The new recipes therefore reach existing repos without a hand edit, and no migration code is needed.
