"""#1747: the baseline of an amended spec is found when answers to stops follow its `done` bullet in the Changelog."""
from __future__ import annotations

from test_205_amended_red_check import (  # noqa: F401  (world is a fixture)
    ALL, AMENDED, BUILT, ALERTS, FILE_LEVEL, LOG_AMENDED, LOG_BUILT, SPEC_ID, red, world,
)

ANSWERS = "\n- 2026-10-06 answer: the stop about the webhook is answered\n- 2026-10-07 answer: one email per rule"


def test_answers_between_done_and_the_amendment_do_not_hide_the_baseline(world, capsys):
    world.spec()
    world.put("tests/test_alerts.py", ALERTS)
    world.put("tests/test_file_level.py", FILE_LEVEL)
    world.commit("spec 007 done")
    world.spec(changelog=LOG_BUILT + ANSWERS)
    answered = world.commit("answers to stops")
    world.spec(criteria=AMENDED, changelog=LOG_AMENDED.replace(LOG_BUILT, LOG_BUILT + ANSWERS), status="approved",
               assumption="Email and webhook.")
    world.commit("amend spec 007")
    rc, rows, lines, err = red(capsys, SPEC_ID, *ALL)
    assert lines[0].startswith("red check: judging the tests of AC-007.2, AC-007.4 (new or changed since "), lines + [err]
    assert answered[:7] in lines[0]
    assert rc == 0, "\n".join(lines) + err
