"""#1661: a session that moves the phase of the ship state is progress for the stall limit, whichever unit it was started for."""
import importlib

from units131_support import SPEC_ID, make_repo


def units():
    return importlib.import_module("units")


def one_session(r, advanced):
    u = units()
    u.prepare(r, "ship", SPEC_ID)
    unit = u.next_open(u._read(r))
    u.start_session(r, unit)
    return u.end_session(r, "ship", SPEC_ID, unit, u.feature_head(r, SPEC_ID), advanced=advanced)


def test_sessions_that_change_neither_head_nor_phase_stall(tmp_path):
    r = make_repo(tmp_path)
    assert one_session(r, False)["stalls"] == 1
    assert one_session(r, False)["stalls"] == 2   # STALL_LIMIT reached: the stop comes as today


def test_a_phase_change_is_progress_without_a_checkpoint(tmp_path):
    r = make_repo(tmp_path)
    assert one_session(r, False)["stalls"] == 1
    ending = one_session(r, True)
    assert ending["checkpoint"] is None and ending["stalls"] == 0
