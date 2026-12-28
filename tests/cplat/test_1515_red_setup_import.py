"""#1515: the red check judges a missing repo module the same in a fixture (setup) as in the test (call), and a keyword
the repo's own code does not take yet as missing behaviour.

Seam: `quiet.main(["test-fast", "--red", ...])` in the spec 205 fixture repo (a fake `devbox` running real pytest).
"""
import pytest

from test_205_red_check import by_name, red, world  # noqa: F401  (fixture)

MOD_HELPER = '''import importlib

import pytest


def mod(name):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name != name:
            raise
        pytest.fail(f"{name} does not exist yet")
'''


def test_a_missing_own_module_failed_in_a_fixture_is_missing_behaviour(world, capsys):
    world.put("tests/test_red.py", MOD_HELPER + '''

@pytest.fixture()
def join():
    return mod("pkg.join_1515")


def test_in_setup(join):
    assert join.run()


def test_in_call():
    assert mod("pkg.join_1515").run()
''')
    rc, judged, _ = red(capsys, "tests/test_red.py")
    got = by_name(judged)
    assert got["test_in_setup"] == ("missing behaviour", "ModuleNotFoundError: No module named 'pkg.join_1515'")
    assert got["test_in_call"][0] == "missing behaviour"
    assert rc == 0


def test_a_missing_third_party_module_failed_in_a_fixture_stays_a_missing_dependency(world, capsys):
    world.put("tests/test_red.py", MOD_HELPER + '''

@pytest.fixture()
def client():
    return mod("testcontainers_1515")


def test_a(client):
    assert client
''')
    rc, judged, _ = red(capsys, "tests/test_red.py")
    assert by_name(judged)["test_a"][0] == "test error (missing dependency: package testcontainers_1515)"
    assert rc == 1


@pytest.mark.parametrize("body", [
    # a fixture that fails for another reason, also while handling an import error that `from None` hides
    "@pytest.fixture()\ndef broken():\n    raise RuntimeError('fixture boom')\n\n\ndef test_a(broken):\n    assert broken\n",
    "@pytest.fixture()\ndef broken():\n    try:\n        import pkg.nope_1515  # noqa: F401\n    except ImportError:\n"
    "        raise RuntimeError('wrong') from None\n\n\ndef test_a(broken):\n    assert broken\n",
    # a typo in the test
    "def test_a():\n    assert undefined_name_1515\n",
])
def test_a_broken_fixture_or_a_typo_stays_a_test_error(world, capsys, body):
    world.put("tests/test_red.py", "import pytest\n\n\n" + body)
    rc, judged, _ = red(capsys, "tests/test_red.py")
    assert by_name(judged)["test_a"][0] == "test error"
    assert rc == 1


REPO_CODE = '''def cleanup(path):
    return path


class Store:
    def save(self, item):
        return item
'''


def test_an_unexpected_keyword_on_the_repos_own_code_is_missing_behaviour(world, capsys):
    world.put("pkg/land.py", REPO_CODE)
    world.put("tests/test_red.py", '''import pytest

from pkg import land
from pkg.land import Store, cleanup


@pytest.fixture()
def store():
    return Store()


def test_module_attribute():
    land.cleanup("x", local=False)


def test_imported_name():
    cleanup("x", local=False)


def test_method(store):
    store.save(1, force=True)


def test_in_a_fixture(made):
    assert made


@pytest.fixture()
def made():
    return land.cleanup("x", local=False)
''')
    rc, judged, _ = red(capsys, "tests/test_red.py")
    got = by_name(judged)
    for name in ("test_module_attribute", "test_imported_name", "test_method", "test_in_a_fixture"):
        assert got[name][0] == "missing behaviour", (name, got[name])
    assert "unexpected keyword argument 'local'" in got["test_module_attribute"][1]
    assert rc == 0


def test_an_unexpected_keyword_on_a_test_helper_stays_a_test_error(world, capsys):
    world.put("pkg/land.py", REPO_CODE)
    world.put("tests/test_red.py", '''from pkg import land  # noqa: F401  (a module with a function of the same name)


def cleanup(path):
    return path


def test_a():
    cleanup("x", local=False)
''')
    rc, judged, _ = red(capsys, "tests/test_red.py")
    assert by_name(judged)["test_a"][0] == "test error"
    assert rc == 1
