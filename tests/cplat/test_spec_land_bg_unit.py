"""Unit tests of `spec_land_bg` details beside the acceptance tests of spec 254: the real seams and edge cases."""
import signal

import spec_land_bg as bg


def test_kill_ignores_a_process_group_that_is_gone(monkeypatch):
    def gone(pid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(bg.os, "killpg", gone)
    bg.kill(1)


def test_kill_sends_sigterm_to_the_group(monkeypatch):
    sent = []
    monkeypatch.setattr(bg.os, "killpg", lambda pid, sig: sent.append((pid, sig)))
    bg.kill(42)
    assert sent == [(42, signal.SIGTERM)]


def test_alive_looks_for_the_spec_land_marker(monkeypatch):
    seen = {}
    monkeypatch.setattr(bg.appship_proc, "alive", lambda pid, marker: seen.update(pid=pid, marker=marker) or True)
    assert bg.alive(5) is True and seen == {"pid": 5, "marker": "spec land"}


def test_last_result_of_a_missing_log_is_the_fixed_text(tmp_path):
    assert bg.last_result(str(tmp_path / "none.log")) == bg.NO_RESULT


def test_next_items_of_a_directory_that_is_no_checkout_is_empty(tmp_path):
    assert bg.next_items(tmp_path / "nowhere", "acme/x") == []
