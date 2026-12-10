**A hung Python test now stops the run about 30 s after its per-test limit and is named (#1391).** The `platform_test_limit`
plugin's SIGALRM limit did not bound a test whose teardown swallowed the limit's exception and blocked again (journey 40: a
test hung 5.5 minutes past the 120 s limit, and `cplat quiet test-fast` waited out its 9 minutes). The plugin now has a hard
backstop per test: 30 s after the limit (the test's own `timeout` when it sets one) the process prints
`hung: <test id>` and every stack and exits; under pytest-xdist the worker is replaced and the run goes on. `cplat quiet
test-fast` also stops a run in which one test has not ended 60 s after its limit, prints the stacks into the log and names the
test as `hung: <test id> … at <file>:<line> in <function>`; a hung test is not run again alone as a possible flake. Python
repos get the plugin with `/platform:update`; Go (`-timeout` panics) and .NET (`--blame-hang-timeout`) already stop hard, a
Java test that ignores interrupts still waits for quiet's 9 minutes.
Caused by: none
