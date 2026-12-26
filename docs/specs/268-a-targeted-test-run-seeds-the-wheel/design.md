# Design — 268 A targeted test run seeds the wheel cache only when needed

This changes one decision of [spec 208's design](../208-test-runs-leave-the-developer-s-disk-as/design.md) ("Seeding by hard links, at run start, in the controller"). Everything else there stays: the run directory and its six top-level entries, `UV_CACHE_DIR`, the 2 GB bound, flow-back from the detached remover, retention, failed-test keeping (A7, AC-268.4).

## Decisions

- **Seeding moves from run start to the first uv start, detected by a `uv` shim on PATH (A2, AC-268.1).** At run start the controller writes two tiny shell scripts, `uv` and `uvx`, into the run's uv cache under `.cplat-runtemp/bin/`. It puts that directory first on `PATH` for the controller and every worker. Every test, and every subprocess of a test (cplat run as a process, `scripts/uv-script.sh`, copier through `uv tool run`), finds `uv` by name through `PATH`. The tests and `scripts/cplat` never start uv by an absolute path. The first shim call seeds the run cache, then `exec`s the real uv, so a run whose tests never start uv creates no link into `W`. An in-process audit hook was rejected because it misses uv started by a subprocess of a test (the cluster fixtures, the pins test, cplat started as a process). A test marker was rejected by A2.
- **Seeding stays exactly 208's `_seed`: once per run, under a lock, before any uv of the run runs (A3, A8, AC-268.2).** The shim calls `runtemp.py --seed <cache> <tag>`. That process takes an exclusive blocking `flock` on `<cache>/.cplat-runtemp/seed.lock`. If `seeded` exists it returns at once. Otherwise it runs `_seed(cache, tag)` and then creates `seeded`, even when seeding was skipped or failed, so a missing, unreadable or cross-device `W` is tried once per run, not once per uv call (AC-268.3). Two workers that start uv at the same moment: one seeds, the other blocks on the lock, then finds `seeded`, and both run uv on the full cache. After the first call the shim's fast path is one shell `[ -e ]` test, so later uv calls pay about a millisecond.
- **Only the run's own cache triggers seeding (AC-268.1, "or otherwise uses the run's uv cache").** The shim seeds only when `$UV_CACHE_DIR` equals the run's cache. A test that points uv at its own cache (the 208 sandbox does) runs the real uv without seeding the outer run. A nested `runtemp` run (the 208 sandbox) puts its own shim in front, so each run seeds its own cache from its own `W`.
- **The real uv is resolved once, at run start, with every runtemp shim directory removed from `PATH`.** So a nested run's shim never `exec`s an outer shim, and the real path is written into the script. With no real `uv` (or `uvx`) on `PATH`, that shim is not written, so `shutil.which("uv")` skips stay correct. `PATH` gets the shim directory only when at least one shim is written.
- **The shim directory lives inside the run's uv cache, not at the run directory's top level.** So AC-208.7's six top-level entries stay as they are. The shim moves aside, is removed and is settled together with `uv-cache/` in every pass, fail, orphan and retention path of 208, with no new code there (AC-268.4). uv ignores unknown top-level names in its cache, `_is_bucket` makes flow-back skip it, and no test or script runs `uv cache clean` or `prune`.
- **The purge of environments in `W` and the 2 GB bound check move with seeding.** Both are part of `_seed` today. A run that starts no uv therefore leaves `W` with the same entries (AC-268.1). `W` only grows through flow-back, and only a uv-using run has anything to flow back, so the bound is still checked before any growth is seeded.
- **Known limit, accepted:** uv started with a `PATH` that drops the shim directory (for example inside `devbox run` within a test, or by an absolute path) runs on an unseeded run cache. It is slower and still correct, which is AC-268.3's guard. No test does this today.
- **Seeding time now counts inside the first uv-using test (and inside tests waiting on its lock), not before the session.** On today's 66,000-file `W` that is about 20 s against the 120 s per-test timeout. The full suite pays it once, as before (A3), and non-uv tests on other workers keep running meanwhile, so AC-268.7 holds or improves.
- **Spec 208's design gets a one-line pointer.** Its seeding bullet says the seeding moved to the first uv start (spec 268), so the two designs do not contradict each other (the spec's third architect note).
- **Existing 208 acceptance tests are adapted, not weakened.** The `SEEDWRITE` scratch test inspects its cache without starting uv, so under this design it would see an empty cache. Its first line now calls `uv --version` through `PATH`, which seeds. `listing`, `links` and `buckets` skip the `.cplat-runtemp` entry. Every assertion stays the same. These tests need a real `uv`, which every entry point has (the launcher is `uv run`). They get `skipif(not shutil.which("uv"))`.
- No ADR: the mechanism lives in `runtemp.py` alone, and no convention is left that later code must follow to stay correct. A test that bypasses the shim is only slower. ADR-108 already covers test time.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `tests/cplat/runtemp.py` | writes the shims, adds their directory to `PATH` (controller, workers, restore at the end), the `--seed` entry of `_main`; `_seed` is no longer called at run start or session start | changed |
| `tests/cplat/test_208_runtemp.py` | `SEEDWRITE` triggers seeding through `uv`; listings skip `.cplat-runtemp`; `skipif` without uv | changed |
| `docs/specs/208-test-runs-leave-the-developer-s-disk-as/design.md` | pointer in the seeding bullet | changed |
| `CONTRIBUTING.md` | the wheel-cache sentence says it is used only by runs whose tests start uv | changed |
| `docs/changelog.d/268-test-runs-seed-only-for-uv.changed.md` | changelog entry | new |

## Contract

### Paths (inside the run's uv cache `C`)

`C` is `<run>/uv-cache` (normal run) or `<basetemp>/uv-cache` (explicit `--basetemp`).

| Path | What |
|---|---|
| `C/.cplat-runtemp/bin/uv`, `C/.cplat-runtemp/bin/uvx` | shim scripts, mode `0o755`; each only when the real tool was found |
| `C/.cplat-runtemp/seed.lock` | empty; the seeding process holds an exclusive `flock` while it seeds |
| `C/.cplat-runtemp/seeded` | empty; exists once seeding for this run finished, was skipped or failed |

Nothing else is added anywhere. The run directory's top level stays `.lock`, `run.json`, `tmp`, `uv-cache`, `temproot`, `manifest`.

### Shim (`C/.cplat-runtemp/bin/<tool>`, all paths `shlex.quote`d absolute paths)

```sh
#!/bin/sh
# runtemp (spec 268): seed this run's uv cache on the first uv start, then run the real <tool>
[ "${UV_CACHE_DIR:-}" = <C> ] && [ ! -e <C>/.cplat-runtemp/seeded ] && <sys.executable> -I <runtemp.py> --seed <C> <tag>
exec <real tool> "$@"
```

`<tag>` is the run's `<pid>-<hex6>`, as used for `W.old-<tag>` and `.purge-<tag>-<n>`.

### Environment

- `PATH = <C>/.cplat-runtemp/bin + os.pathsep + <PATH before the run>` in the controller and in every worker (passed in `workerinput["runtemp"]` with `UV_CACHE_DIR` and `PYTEST_DEBUG_TEMPROOT`), only when a shim was written. Restored in the controller at `pytest_unconfigure` like the other two.
- Real tool lookup: `shutil.which(tool, path=<PATH without entries ending in ".cplat-runtemp/bin">)`.

### `runtemp.py --seed <C> <tag>` (a `_main` branch)

```
fd = open(C/.cplat-runtemp/seed.lock, O_RDWR|O_CREAT); flock(fd, LOCK_EX)    # blocking
if not exists(C/.cplat-runtemp/seeded):
    try: _seed(C, tag)                       # unchanged: bound check, env purge, archives then pointers
    finally: create C/.cplat-runtemp/seeded
close(fd); exit 0                            # never raises, never prints, no os.nice, no _hold
```

### When things happen

| Moment | Before (208) | Now |
|---|---|---|
| run start, normal | `_seed` | write shims, set `PATH`; no read of `W` |
| session start, explicit `--basetemp` | `_seed` | write shims (after pytest empties the basetemp) |
| first shim call with the run's `UV_CACHE_DIR` | — | `_seed` once, under the lock |
| end of run | flow-back from the detached remover | unchanged |

### Testability

The 208 sandbox (`tests/cplat/runtemp_support.py`) works as it is: a scratch suite with no uv call must leave `W` entries and their `st_nlink` unchanged and `C/.cplat-runtemp/seeded` absent (AC-268.1). A scratch test that runs `uv` through `PATH` sees `W`'s entries in its cache (AC-268.2 with real wheels and `UV_OFFLINE=1`; two xdist workers starting at the same moment both succeed). The sandbox drops the outer `UV_*` variables but passes `PATH` on. The nested run therefore resolves the real uv past the outer shim.
