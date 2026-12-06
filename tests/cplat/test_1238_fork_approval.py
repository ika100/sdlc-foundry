"""#1238: `cplat pr wait` names the runs that wait for approval, instead of a no-checks timeout."""
import pytest

import pr as prmod
import ship
from test_tags_and_wait import fake  # noqa: F401  (fixture)

PR = "https://github.com/acme/other/pull/5"


def test_runs_waiting_for_a_fork_pr_approval_are_named(fake, tmp_path):  # noqa: F811
    """The issue's case: the head's runs are `action_required`, so no check is reported; the wait says so (#1238)."""
    fake.checks = [[]]
    fake.main_runs = [{"databaseId": 7, "status": "action_required", "conclusion": "", "workflowName": "CI",
                       "workflowDatabaseId": 1, "event": "pull_request"}]
    with pytest.raises(ship.NoChecks, match="1 run\\(s\\) wait for approval: approve them in Actions"):
        prmod.wait(tmp_path, PR, True, 3600, 10, 300)
    assert fake.merges == []
