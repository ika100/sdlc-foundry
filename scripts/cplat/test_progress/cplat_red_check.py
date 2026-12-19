"""pytest plugin injected by `cplat quiet test-fast --red` (spec 205): records why each test phase failed or passed.

Only pytest hooks, no imports from `cplat`. Every process (an xdist worker too) appends JSON lines to the file named by
CPLAT_RED_FILE; the process without `workerinput` writes the start record. The options stay in the environment because
xdist workers read them there; the classifier ignores records of files it was not given.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import sys

import pytest

ENV = "CPLAT_RED_FILE"
_PATH: str | None = None   # #1048: read at start, since a suite's autouse fixture may unset CPLAT_* during the tests


def _path() -> str | None:
    return _PATH or os.environ.get(ENV) or None


def _append(record: dict) -> None:
    path = _path()
    if not path:
        return
    data = (json.dumps(record) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def pytest_configure(config) -> None:
    global _PATH
    _PATH = os.environ.get(ENV) or None
    if not hasattr(config, "workerinput"):
        _append({"kind": "start", "sys_path": [os.path.realpath(p or ".") for p in sys.path if isinstance(p, str)]})


def _module_file(name: str | None) -> str | None:
    if not name:
        return None
    try:
        mod = sys.modules.get(name)
        file = getattr(mod, "__file__", None) if mod is not None else None
        if not file:
            import importlib.util
            spec = importlib.util.find_spec(name)
            file = spec.origin if spec is not None and spec.origin and os.path.isabs(spec.origin) else None
        return os.path.realpath(file) if file else None
    except Exception:  # noqa: BLE001  (a module that cannot be found has no file)
        return None


def _fixture_defined(session, name: str) -> bool | None:
    """Whether the session's fixture manager knows a definition of `name` (None when it cannot be read)."""
    try:
        return bool(session._fixturemanager._arg2fixturedefs.get(name))
    except Exception:  # noqa: BLE001
        return None


def _chained_import_error(exc):
    """The ImportError naming a module that `exc` was raised from or while handling (`pytest.fail` in an `except
    ModuleNotFoundError`, #1515), else None; `raise ... from None` hides it."""
    seen = 0
    while exc is not None and seen < 5:
        nxt = exc.__cause__ if exc.__cause__ is not None else (None if exc.__suppress_context__ else exc.__context__)
        if isinstance(nxt, ImportError) and getattr(nxt, "name", None):
            return nxt
        exc, seen = nxt, seen + 1
    return None


_KEYWORD = re.compile(r"^([\w.]+)\(\) got an unexpected keyword argument")


def _callee_files(exc, excinfo) -> list[str]:
    """For `f() got an unexpected keyword argument`: the files defining the callable `f` names, found among the values
    the frame that made the call sees (#1515). The callee's frame never starts, so the traceback ends in the caller."""
    m = _KEYWORD.match(str(exc)) if isinstance(exc, TypeError) else None
    tb = excinfo.tb
    if m is None or tb is None:
        return []
    while tb.tb_next is not None:
        tb = tb.tb_next
    frame, qual = tb.tb_frame, m.group(1)
    parts = qual.split(".")
    names = {**frame.f_globals, **frame.f_locals}
    direct = names.get(parts[0])      # `cleanup(...)` or `Store(...)`: the name the frame binds is the callee
    values = [direct] if isinstance(direct, type) or inspect.isroutine(direct) else list(names.values())
    files: set[str] = set()
    for value in values:
        bases = [value] if isinstance(value, (type, type(sys))) else [value, type(value)]
        for base in bases:
            if isinstance(base, type(sys)):
                chain = parts
            elif getattr(base, "__qualname__", None) == parts[0]:
                chain = parts[1:]
            else:
                continue
            obj = base
            for p in chain:
                obj = inspect.getattr_static(obj, p, None)
                if obj is None:
                    break
            if isinstance(obj, (staticmethod, classmethod)):
                obj = obj.__func__
            if obj is None or getattr(obj, "__qualname__", None) != qual:
                continue
            try:
                files.add(os.path.realpath(inspect.getfile(inspect.unwrap(obj))))
            except (TypeError, ValueError):
                continue
    return sorted(files)


def _describe(excinfo, session=None) -> dict:
    exc = excinfo.value
    if type(exc).__name__ == "CollectError" and exc.__cause__ is not None:   # pytest wraps an import error of a test module
        exc = exc.__cause__
        excinfo = pytest.ExceptionInfo.from_exception(exc)
    if not isinstance(exc, ImportError) and (chained := _chained_import_error(exc)) is not None:
        exc = chained
        excinfo = pytest.ExceptionInfo.from_exception(exc)
    module = None
    if isinstance(exc, ImportError):
        module = getattr(exc, "name", None)
    elif isinstance(exc, AttributeError):
        obj = getattr(exc, "obj", None)
        if isinstance(obj, type(sys)):
            module = obj.__name__
    frames = []
    try:
        for entry in excinfo.traceback:
            frames.append(os.path.realpath(str(entry.path)))
    except Exception:  # noqa: BLE001
        pass
    fixture = getattr(exc, "argname", None) if type(exc).__name__ == "FixtureLookupError" else None
    return {
        "exc": [c.__name__ for c in type(exc).__mro__ if c is not object],
        "message": str(exc),
        "module": module,
        "module_file": _module_file(module),
        "top_file": _module_file(module.split(".", 1)[0]) if module else None,
        "frames": frames,
        "callee_files": _callee_files(exc, excinfo),
        "fixture": fixture if isinstance(fixture, str) else None,
        "fixture_defined": _fixture_defined(session, fixture) if isinstance(fixture, str) else None,
        "errno": exc.errno if isinstance(exc, OSError) else None,
        "filename": str(exc.filename) if isinstance(exc, OSError) and exc.filename is not None else None,
    }


def _file_of(node) -> str:
    path = getattr(node, "path", None)
    return os.path.realpath(str(path if path is not None else node.fspath))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    try:
        report = outcome.get_result()
        if report.outcome == "passed" and call.when != "call":
            return
        record = {
            "kind": "test",
            "nodeid": item.nodeid,
            "file": _file_of(item),
            "when": call.when,
            "outcome": report.outcome,
            "xfail": hasattr(report, "wasxfail"),
            "smoke": item.get_closest_marker("smoke") is not None,
            "exc": None, "message": "", "module": None, "module_file": None, "frames": [],
        }
        if call.excinfo is not None:
            record.update(_describe(call.excinfo, item.session))
        _append(record)
    except Exception:  # noqa: BLE001  (recording never changes the run)
        pass


def pytest_exception_interact(node, call, report) -> None:
    if not isinstance(node, pytest.Collector) or call.excinfo is None:
        return
    try:
        rec = {"kind": "collect", "file": _file_of(node)}
        rec.update(_describe(call.excinfo, node.session))
        _append(rec)
    except Exception:  # noqa: BLE001
        pass
