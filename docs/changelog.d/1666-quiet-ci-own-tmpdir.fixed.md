**`cplat quiet ci` has a temp folder of its own and shares the test workers.** It runs with a `TMPDIR` that is removed at the end (also when stopped) and registered for the unit's end, counts as a live run for the worker budget of the others, and `scripts/ci-local.sh` takes its pytest worker count from `TEST_FAST_WORKERS` (`auto` only without it). A cplat test suite started without `cplat quiet` keeps its `uv-*.lock` files out of the shared temporary folder.

Caused by: unknown
