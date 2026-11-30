"""#1151: the person's own request to promote is the override of an environment limit.

The refusal names that way first (a ready flag with the request as the reason), so a coordinator proceeds on the
request instead of asking with "hold" first; the request then shows as the accepted reason in the output and PR body."""
import json

import pytest

from test_190_environment_limit import SPEC_ID, limited, opened, staging_pinned, to  # noqa: F401  (fixtures)
from test_gitops import gh, gitops_repo  # noqa: F401  (fixtures)
from test_promote_digest import attempt, unchanged

FLAG = "--accept-environment-limit"
REQUEST = "Requested: promote both components to staging."


@pytest.mark.parametrize("target", ["staging", "prod"])
def test_the_refusal_offers_the_request_as_the_override_first(limited, capsys, target):  # noqa: F811
    rc, out = attempt(to(limited, target), capsys)
    assert rc == 1 and unchanged(limited)
    hint = out[out.index("environment limit"):]
    assert f'{FLAG} "Requested: ' in hint
    assert hint.index(FLAG) < hint.index("--amend 042"), "the person's request comes before widening the spec"


def test_the_dry_run_json_carries_the_override_to_run(limited, capsys):  # noqa: F811
    rc, out = attempt(to(limited, "staging", "--dry-run", "--json"), capsys)
    got = json.loads(out)
    assert rc == 1 and got["override"].startswith(f'{FLAG} "Requested: ')


def test_the_request_as_reason_promotes_and_is_recorded(limited, opened, capsys):  # noqa: F811
    rc, out = attempt(to(limited, "staging", "--pr", FLAG, REQUEST), capsys)
    assert rc == 0 and len(opened) == 1
    line = f"environment limit accepted: {SPEC_ID} (dev): {REQUEST}"
    assert line in out and line in opened[0]
