---
spec_id: 268-a-targeted-test-run-seeds-the-wheel
shape: platform
spec_hash: 9e698cbd91fd
summary: "Seed the run's uv cache from the test wheel cache on the first uv start (a uv shim on PATH), not at run start, so runs whose tests start no uv skip the 20 s seeding"
tasks:
  - id: t1
    title: "runtemp: seed the run cache on the first uv start through a PATH shim"
    files: [tests/cplat/runtemp.py, tests/cplat/test_208_runtemp.py, docs/specs/208-test-runs-leave-the-developer-s-disk-as/design.md, CONTRIBUTING.md, docs/changelog.d/268-test-runs-seed-only-for-uv.changed.md]
    covers: [AC-268.1, AC-268.2, AC-268.3, AC-268.4, AC-268.5, AC-268.6, AC-268.7]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 268 A targeted test run seeds the wheel cache only when needed

The contract (shim paths and script, `PATH`, the `--seed` entry, when seeding happens) is in [design.md](design.md). One task: the shim, the moved seeding and the adapted 208 tests only pass together.

## t1 — runtemp: seed the run cache on the first uv start through a PATH shim

**Files:** tests/cplat/runtemp.py, tests/cplat/test_208_runtemp.py, docs/specs/208-test-runs-leave-the-developer-s-disk-as/design.md, CONTRIBUTING.md, docs/changelog.d/268-test-runs-seed-only-for-uv.changed.md
**Covers:** AC-268.1, AC-268.2, AC-268.3, AC-268.4, AC-268.5, AC-268.6, AC-268.7
**Goal:** A cplat test run no longer hard-links `W` into its uv cache at start. It writes `uv`/`uvx` shims into `<uv-cache>/.cplat-runtemp/bin/` and puts that directory first on `PATH`. The first shim call with the run's `UV_CACHE_DIR` seeds the cache once, under a lock, then `exec`s the real tool. Runs without uv pay nothing. Runs with uv find the same warm cache as before, serial and with xdist.

**Implementation notes:**
- `RunTemp.start()`: drop the `_seed` call. Resolve the real `uv`/`uvx` with `shutil.which(tool, path=...)` over `PATH` minus entries ending in `.cplat-runtemp/bin`. In normal mode write the shims now (the uv cache exists from `_create_run`). Add `PATH` to `self.values` only when a tool was found. Record `PATH` in `self.earlier` so `finish()` restores it.
- `_Controller.pytest_sessionstart` (explicit `--basetemp`): replace the `_seed` call with writing the shims, after `getbasetemp()` emptied the directory and `uv-cache/` is created.
- Shim text exactly as in design.md, Contract. Quote every path with `shlex.quote`, mode `0o755`, written via a temp name and `os.rename`.
- `_main`: add `--seed <C> <tag>`. Take a blocking `flock` on `C/.cplat-runtemp/seed.lock` (created if missing). If `seeded` is missing, run `_seed(Path(C), tag)` and then create `seeded` in a `finally`. Never raise, no `os.nice`, no `_hold`.
- Workers already copy `workerinput["runtemp"]` into `os.environ`, so `PATH` reaches them with no new code. Check that `ENV_NAMES`-style restore covers `PATH`.
- `_seed`, `_flow_back`, retention, `_keep_failed`, the removal paths: unchanged. `.cplat-runtemp` lies inside `uv-cache/` and `_is_bucket` filters it.
- `test_208_runtemp.py`: in `SEEDWRITE`, call `subprocess.run(["uv", "--version"], capture_output=True)` first, so the scratch test seeds through the shim. `listing`, `links` and `buckets` skip names starting with `.cplat-runtemp`. Mark the tests that use `SEEDWRITE` `skipif(not shutil.which("uv"))`. Change no assertion.
- `docs/specs/208-*/design.md`: one sentence in the "Seeding by hard links, at run start" bullet saying spec 268 moved seeding to the first uv start (see its design).
- `CONTRIBUTING.md` line 52: the wheel cache is used (seeded) only by runs whose tests start uv. Changelog fragment `changed`: targeted test runs without uv no longer spend about 20 s seeding the wheel cache. Use the README's format.
- Measure by hand on the developer's machine (A1). AC-268.5: 3 runs of `devbox run test-fast -- tests/cplat/test_267_mutation_platform.py`, median ≤ 5 s, plus `find ~/.cache/sdlc-foundry/test-wheels -type f | wc -l` ≥ 60,000. AC-268.6: the `cplat spec mutate 267-a-build-acts-on-mutation-survivors` report line. AC-268.7: full `devbox run test-fast` before and after, then the CI shard sums against main's latest green run. Put the numbers in the verification notes for the PR.

**Done when:** the acceptance tests of AC-268.1 to AC-268.4 pass, `tests/cplat/test_208_runtemp.py` passes serial and with `-n auto`, `devbox run test-fast` is green, and the AC-268.5 to AC-268.7 measurements are recorded and within their bounds.
