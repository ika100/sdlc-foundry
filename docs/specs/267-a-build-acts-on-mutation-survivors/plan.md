---
spec_id: 267-a-build-acts-on-mutation-survivors
shape: platform
spec_hash: 337c8a4789b8
summary: cplat spec mutate checks shape platform on changed scripts/cplat/**/*.py lines; a red baseline under --write is written as a setup error instead of stopping
tasks:
  - id: t1
    title: Mutation check for shape platform, setup error in the section, bytecode guard
    files: [scripts/cplat/mutation.py, tests/cplat/test_mutation_sources.py, docs/changelog.d/267-mutation-check-platform-code.added.md]
    covers: [AC-267.1, AC-267.2, AC-267.3]
    parallel_safe: true
    depends_on: []
    done: true
---

## t1 — Mutation check for shape platform, setup error in the section, bytecode guard

**Files:** scripts/cplat/mutation.py, tests/cplat/test_mutation_sources.py, docs/changelog.d/267-mutation-check-platform-code.added.md
**Covers:** AC-267.1, AC-267.2, AC-267.3
**Goal:** `cplat spec mutate` mutates the changed lines of `scripts/cplat/**/*.py` for a spec of shape `platform` exactly as it mutates `src/**/*.py` for the Python shapes, reports a branch without such a change as skipped, and under `--write` records a red baseline as a setup error in `## Mutation check (report only)` instead of exiting 1. Contract: design.md, Contract.

**Implementation notes:**
- `SOURCES = {"service-python": "src", "library-python": "src", "platform": "scripts/cplat"}`; `SHAPES = tuple(SOURCES)`; `mutate` passes `SOURCES[shape]` to `changed_lines`.
- `changed_lines(root, base, source="src")`: `git diff -U0 base...HEAD -- <source>`; keep only `.py` files and drop test files (`test_*.py`, `*_test.py`, `conftest.py` by basename). The default keeps the spec 152 tests' calls working.
- In `mutate`, keep only traced files whose basename is `test_*.py` or `*_test.py` before the "no test names a criterion of the spec" check (the platform's default trace globs `tests/**/*` also find fixtures and support modules).
- `class SetupError(PlatformError)`; `mutate` raises it for the red baseline (same message and hint as today, so `pytest.raises(PlatformError, match="fail before any mutation")` still holds).
- `main`: under `--write`, catch `SetupError` from the in-place run and use `{"spec", "status": "error", "reason": str(e)}`; `render` turns `status == "error"` into `Setup error: <reason>.`; the write, `runs.mark` and the secrets scan run as for any result, and the exit code is the scan's. Without `--write` the error still propagates (exit 1).
- `mutate_copy` is unchanged: a setup error in the copy saves nothing, so `--write` re-checks in place and decides there.
- Bytecode guard: `run_tests` passes `repo_env({"PYTHONDONTWRITEBYTECODE": "1"})`; in the mutant loop, remove `<dir>/__pycache__/<stem>.*.pyc` of the mutated file after writing the mutant and again after the restore (in the `finally`). `run_tests` stays a replaceable seam with the same signature.
- No lazy import in `mutation.py` may run between writing a mutant and its restore (an in-place run may be mutating `scripts/cplat` itself).
- Module docstring: name the three shapes and their roots, and the setup error under `--write`.
- Unit tests in `tests/cplat/test_mutation_sources.py`: test files under a source root are not mutated; non-test traced files are not passed to the tests; the `.pyc` of the mutated file is gone after a mutant run; `render` of an error result.
- Changelog fragment `docs/changelog.d/267-mutation-check-platform-code.added.md` (format: `docs/changelog.d/README.md`): the mutation check now also runs on the platform's own `scripts/cplat` code and reports a red baseline in verification.md.

**Done when:** the spec 267 acceptance tests and `tests/cplat/test_152_mutation.py` pass, `devbox run test-fast -- tests/cplat/test_mutation_sources.py` passes, and `cplat platform pr-check` reports no fragment problem.
