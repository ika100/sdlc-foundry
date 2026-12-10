**A platform test no longer moves the CI checkout to main mid-shard, and a guard fails any test that does (#1395).** The
dispatcher tests that restart the dispatcher (every `dispatch*` module imported afresh) lost the test patch that hides the
launcher's platform checkout, so a unit start ran `git checkout --detach origin/main` in the checkout the suite ran from whenever
it was detached and behind origin/main, as a pull request's merge commit on CI is: the rest of the shard ran main's code (PRs
#1391, #1392). The test world now patches the fresh module too, and `tests/cplat` records the checkout's HEAD at session start
and fails the test after which it differs (on CI also the `git status` tree; `CPLAT_CHECKOUT_GUARD=off|head|full`).
Caused by: #1142
