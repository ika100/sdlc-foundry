"""Issue 1634: the duration split balances the shards, and the shard report and check-shards show planned vs measured seconds."""
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

from support238 import SCRIPTS

CHECK = SCRIPTS / "check-shards.py"


def citests():
    import citests as mod
    return mod


def _durations(seed: int, n: int = 120) -> dict[str, float]:
    rnd = random.Random(seed)
    return {f"t/test_x.py::t{i:03d}": round(rnd.choice([0.1, 0.5, 2.0, 9.0, 31.0]) * rnd.random() + 0.05, 2) for i in range(n)}


@pytest.mark.parametrize("seed", range(5))
def test_split_keeps_every_test_once_and_never_worsens_longest_first(seed):
    durations = _durations(seed)
    ids = sorted(durations)
    shards, estimates = citests().split(ids, durations, 4)
    assert sorted(i for s in shards for i in s) == ids
    # plain longest-first, written out here
    sums = [0] * 4
    for i in sorted(ids, key=lambda x: (-round(durations[x] * 100), x)):
        sums[sums.index(min(sums))] += round(durations[i] * 100)
    assert max(estimates) <= max(sums) / 100
    assert [round(sum(durations[i] for i in s), 2) for s in shards] == pytest.approx(estimates, abs=0.011)


def test_split_is_deterministic():
    durations = _durations(7)
    ids = sorted(durations)
    assert citests().split(ids, durations, 4) == citests().split(ids, durations, 4)


def test_split_swaps_to_fix_a_longest_first_imbalance():
    # Longest-first gives {5,3,3} = 11 vs {4,4,3} = 11? Use a known bad case: 2 shards, 3 3 2 2 2 -> LPT 7 vs 5, optimum 6 vs 6.
    durations = {f"a::t{i}": d for i, d in enumerate([3, 3, 2, 2, 2])}
    shards, estimates = citests().split(sorted(durations), durations, 2)
    assert max(estimates) == 6.0


def _report(shard, wall, estimate=None, measured=None):
    data = {"shard": shard, "total": 2, "collected": ["a", "b"], "ran": ["a"] if shard == 1 else ["b"], "wall_s": wall,
            "slowest": [{"id": "a", "s": 1.0}]}
    if estimate is not None:
        data["estimate_s"] = estimate
    if measured is not None:
        data["measured_s"] = measured
    return data


def _check(tmp_path: Path, reports: list[dict]):
    paths = []
    for r in reports:
        p = tmp_path / f"shard-{r['shard']}.json"
        p.write_text(json.dumps(r), encoding="utf-8")
        paths.append(str(p))
    out = tmp_path / "timing.json"
    res = subprocess.run([sys.executable, str(CHECK), "--timing-out", str(out), *paths], capture_output=True, text=True)
    return res, out


def test_check_shards_prints_planned_measured_wall_and_balance(tmp_path):
    res, out = _check(tmp_path, [_report(1, 100, 90, 80), _report(2, 120)])
    assert res.returncode == 0, res.stdout
    assert "shard 1: planned 90.0 s, measured tests 80.0 s, wall 100.0 s" in res.stdout
    assert "shard 2: planned -, measured tests -, wall 120.0 s" in res.stdout
    assert "balance: slowest shard 120.0 s = 109 % of the mean (limit 110 %)" in res.stdout
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["per_shard"]["1"] == {"planned_s": 90, "measured_s": 80, "wall_s": 100}
    assert doc["balance_pct"] == 109.1


def test_balance_over_the_limit_does_not_change_the_exit_code(tmp_path):
    res, _ = _check(tmp_path, [_report(1, 10), _report(2, 300)])
    assert res.returncode == 0
    assert "balance: slowest shard 300.0 s = 194 % of the mean" in res.stdout


def test_check_shards_rejects_a_non_numeric_measured_s(tmp_path):
    res, _ = _check(tmp_path, [_report(1, 10), {**_report(2, 10), "measured_s": "x"}])
    assert res.returncode == 2
