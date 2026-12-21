# Design — 267 The mutation check runs on platform code too

## Decisions

- The mutable source root is a per-shape table in `scripts/cplat/mutation.py` (`SOURCES = {"service-python": "src", "library-python": "src", "platform": "scripts/cplat"}`), and `SHAPES` becomes its keys. Not a new `shapes.yml` key: the check is Python-only (non-goal: other languages), and a registry key would need a `shapes.py check` schema change for three entries (AC-267.1, AC-267.2).
- Only `*.py` files under the root are mutated, and never a test file (`test_*.py`, `*_test.py`, `conftest.py`), so the non-goal "no mutation of test files" holds even if one lands under a source root.
- The tests run per mutant are the traced files that pytest collects as tests (`test_*.py` or `*_test.py`). The platform has no `test_globs` in `shapes.yml`, so its trace uses the default `tests/**/*`, which also finds fixtures, Markdown, JSON and support modules that name a criterion; passing those to pytest would make the baseline red for a reason that has nothing to do with the tests (AC-267.1, AC-267.3).
- A red baseline under `--write` is written to the section as a setup error and exits 0 (unless the secrets scan fails), so verification.md always carries the result and the build never stops on the check (AC-267.3). Without `--write` the setup error still exits 1, as spec 152 defined for the bare command.
- Each mutant run gets `PYTHONDONTWRITEBYTECODE=1`, and the mutated file's `__pycache__/<stem>.*.pyc` is removed before the run and after the restore. Python checks a `.pyc` by source mtime in whole seconds and size; a same-size mutant (`18 → 19`) written within the second of a cached `.pyc` would otherwise run the unmutated (or a stale mutated) module. This matters more for in-place runs in the platform checkout, which has `__pycache__` from earlier test runs.
- The order stays: `--start` before the reviewer, `--write` after it (note "Today the check is started in the background..." is followed). `plugins/component/commands/build.md` needs no change: step 4 already says the check never fails the build.
- Departs from note "A changelog fragment and plugin version bumps are needed.": no plugin version bump, because no file under `plugins/` changes (CONTRIBUTING.md bumps a plugin only when its directory changes); the changelog fragment is in t1.
- No ADR: the choices are local to `mutation.py`.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/mutation.py` | shape → source root; test-file filters; setup error as a result under `--write`; bytecode guard per mutant run | changed |
| `docs/changelog.d/267-mutation-check-platform-code.added.md` | changelog fragment | new |

## Contract

`cplat spec mutate <id> [--base REF] [--max N] [--budget SECONDS] [--write | --start | --copy] [--json]`: flags and defaults unchanged (`--max` 20, `--budget` 90, `--base` origin/main).

Shapes checked: `service-python`, `library-python` (root `src/`), `platform` (root `scripts/cplat/`). Any other shape: `{"spec": <id>, "status": "skipped", "reason": "no mutation check for shape <shape> yet"}`.

Python API (tests use these seams; existing seams `run_tests`, `clock`, `prepare`, `sleep`, `spawn` unchanged):

```python
SOURCES: dict[str, str]                      # shape -> source root (repo-relative, no trailing slash)
SHAPES: tuple[str, ...]                      # == tuple(SOURCES)
class SetupError(PlatformError): ...         # the acceptance tests fail before any mutation
def changed_lines(root: Path, base: str, source: str = "src") -> dict[str, set[int]]
    # "<source>/**/*.py" file (repo-relative) -> changed line numbers since base; test files excluded
def mutate(root, spec_id, base="origin/main", limit=MAX_MUTANTS, budget=BUDGET) -> dict   # raises SetupError on a red baseline
def render(result: dict) -> str
```

Result dicts (`--json` prints them; `render` turns them into the section):

- done: unchanged from spec 152 — `{"spec", "status": "done", "tests", "mutants", "tested", "killed", "score", "seconds", "budget", "budget_hit", "survivors": ["<file>:<line> <mutation>", ...]}`; `<file>` is repo-relative, e.g. `scripts/cplat/units.py:42 Lt → GtE` (AC-267.1).
- skipped: `{"spec", "status": "skipped", "reason"}` with reason `no mutation check for shape <s> yet` | `no test names a criterion of the spec` | `no changed source line to mutate` (AC-267.2: a platform branch that changed no `scripts/cplat/**/*.py` line gets the last one).
- error (new, only produced by `--write`): `{"spec", "status": "error", "reason": "the acceptance tests of <id> fail before any mutation"}`.

Section in verification.md (heading fixed, A9):

```
## Mutation check (report only)

Skipped: <reason>.
```
```
## Mutation check (report only)

Setup error: the acceptance tests of <id> fail before any mutation.
```

The done form is unchanged from spec 152 (score line, optional budget line, `Survived ...:` list of `` - `<file>:<line> <mutation>` ``).

Exit codes: 0 for done, skipped, and `--write` with a setup error; 1 for a setup error without `--write`, an unknown spec, or a failed secrets scan under `--write`.
