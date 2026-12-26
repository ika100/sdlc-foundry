"""Spec 265 acceptance test (AC-265.6): a real usage-limit message ends a `cplat headless` run instead of pausing it.

The units world of spec 131 with the wrapper of spec 184 (`test_184_pause`): the fake `claude` prints the CLI's usage-limit message
for task t2. With `CPLAT_USAGE_LIMIT_END=1` (what the build command sets) the run does not sleep, starts no later session and ends with
the result line `usage limit: resets at <time>`, which `headless.stop_of` maps to the stop reason `usage-limit`.
"""
import datetime as dt

import headless
import usagelimit
from test_184_pause import NOW, T, limit_message, lines_of, lw, one_task_per_unit  # noqa: F401  (fixtures, helpers)
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)


def test_a_usage_limit_message_ends_the_run_without_a_pause_when_asked_ac_265_6(lw, T, store, capsys, monkeypatch):  # AC-265.6
    monkeypatch.setenv(usagelimit.END_ENV, "1")
    reset = NOW + dt.timedelta(hours=4)
    lw.set({"task:t2": [limit_message(reset)]})
    lw.w.run()
    assert T.sleeps == []                                                       # it did not wait for the reset
    assert lw.units() == ["red-tests", "task:t1", "task:t2"]                    # and started no session after the limit
    result = [ln for ln in lines_of(capsys) if ln.startswith("HEADLESS shop-api: usage limit: resets at ")]
    assert result and str(reset.year) in result[0]
    stop = result[0].split("HEADLESS shop-api: ", 1)[1]
    assert headless.stop_of(stop, 1) == ("usage-limit", "abandoned")
    rec = [r for r in stored(store) if r["kind"] == "headless"][-1]
    assert rec["outcome"] == "abandoned"
