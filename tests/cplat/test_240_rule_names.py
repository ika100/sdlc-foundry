"""Spec 240 (AC-240.6): `--rules-finding` accepts every rule name `red_rules.RULES` knows, not a second hard-coded list."""
import red_rules
from test_runs_agents import agent, begin, end, entry  # noqa: F401
from test_runs_agents import repo as agent_repo  # noqa: F401  (fixture)
from test_runs import clock, mem, store  # noqa: F401  (fixtures)


def test_every_red_rules_name_is_one_tester_event_ac_240_6(agent_repo, store):  # AC-240.6
    begin(agent_repo)
    args = []
    for i, rule in enumerate(red_rules.RULES, start=1):
        args += ["--rules-finding", f"{rule} tests/cplat/test_x.py:{i}"]
    assert agent(agent_repo, "tester", *args) == 0
    t = entry(end(agent_repo, store), "svc-go:tester")
    got = [e for e in t["events"] if e["reason"] == "rules finding"]
    assert sorted(e["rule"] for e in got) == sorted(red_rules.RULES)
    assert "short-interface" in {e["rule"] for e in got}
