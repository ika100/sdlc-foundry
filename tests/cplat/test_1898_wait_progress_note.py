"""#1898: the `TIMEOUT:` line of a long `cplat quiet test-fast` says how far the run is, how long the last full run took
(never compared with a run of a few files) and that cplat stops a hung run itself."""
import os

import quiet_limit


def _run(folder, name, ended, *, full, age=0.0, now=10_000.0):
    log = folder / f"{name}-test-fast.log"
    progress = folder / f"{name}-test-fast.log.progress"
    progress.write_text("".join(f"start t{i}\nend t{i}\n" for i in range(ended)))
    os.utime(progress, (now - age, now - age))
    if full:
        (folder / f"{name}-test-fast.log.full").write_text("")
    return log, progress


def test_note_names_tests_done_last_end_last_full_run_and_the_hung_rule(tmp_path):
    log, progress = _run(tmp_path, "20260101-000000", 7, full=True, age=3000)
    quiet_limit.record_full_run(log, 1908, progress)
    log2, _ =_run(tmp_path, "20260101-010000", 3, full=True, age=120)
    note = quiet_limit.progress_note(tmp_path, now=10_000.0)
    assert "3 tests ended, the last 2 min ago" in note
    assert "the last full run (7 tests) took 32 min" in note
    assert "cplat stops a hung run itself" in note and "3 min" in note and "10 min" in note
    assert "do not escalate" in note
    assert log2.name.endswith("test-fast.log")


def test_a_run_of_a_few_files_is_not_compared_with_a_full_run(tmp_path):
    log, progress = _run(tmp_path, "20260101-000000", 7, full=True, age=3000)
    quiet_limit.record_full_run(log, 1908, progress)
    _run(tmp_path, "20260101-010000", 2, full=False)
    note = quiet_limit.progress_note(tmp_path, now=10_000.0)
    assert "full run" not in note
    assert "2 tests ended" in note


def test_note_without_any_progress_file_still_says_cplat_stops_a_hung_run(tmp_path):
    assert "cplat stops a hung run itself" in quiet_limit.progress_note(tmp_path)
