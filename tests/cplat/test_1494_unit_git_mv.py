"""#1494: an unattended unit may move files with `git mv` and create directories with `mkdir` inside its worktree; the force forms
of `git mv` and a `mkdir` outside the worktree stay refused."""
import pytest

import denyrules
import preflight

B = "feature/248-x"


def allowed(command: str) -> bool:
    allow = preflight.run_allowlist("/component:ship", [B])
    return any(preflight.matches(r, command) for r in allow) and not any(
        denyrules.refuses(r, command) for r in denyrules.refused_rules("main"))


@pytest.mark.parametrize("command", ["git mv templates/gitops-app/devbox.json devbox.json", "git mv -k src/a.py src/new-file.py",
                                     "mkdir -p templates/x/scripts", "mkdir docs"])
def test_a_unit_may_move_files_and_make_directories(command):
    assert allowed(command)


@pytest.mark.parametrize("command", ["git mv -f a.py b.py", "git mv --force a.py b.py", "git mv a.py b.py -f",
                                     "git mv a.py b.py --force", "mkdir -p /etc/x", "mkdir ../outside", "mkdir -p src/../../x",
                                     "mkdir ~/x", "mkdir -p $HOME/x"])
def test_forced_moves_and_directories_outside_the_worktree_stay_refused(command):
    assert not allowed(command)


@pytest.mark.parametrize("command", ["/component:build", "/component:ship", "/system:ship"])
def test_every_unit_command_gets_the_move_rules_and_the_deny_check_passes(command):
    assert {"Bash(git mv *)", "Bash(mkdir *)"} <= set(preflight.run_allowlist(command, [B]))
    assert denyrules.problem(denyrules.refused_rules("main"), "main", [B]) is None
