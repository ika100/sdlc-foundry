"""Spec 296 support (not a test module): the content a person-only change proposes, and the bound answer a person records.

The world is the one of spec 239 (`support_239.world`: a repo on its feature branch, a bare `origin`, the run store). A bound answer
is the Changelog line the contract of spec 296 names, written by hand (never through `testdiff_person`, so that a missing module
fails the test that asks for it and not its setup):

    - <date> answer to the stop of <unit> approved by the user: "<text> (<file>, lines <ranges>, sha256 <64 hex>)"
"""
from __future__ import annotations

import base64
import hashlib
import zlib

import answer_records
import spec
import testdiff_defer
from support_239 import FILE, OLD, SPEC, WHY, git  # noqa: F401  (re-exported)

# one skip is added before test_hook: a person-only refusal (`adds a skip`), the changed line range is `15`
SKIPPED = OLD.replace("def test_hook():", "@pytest.mark.skip\ndef test_hook():")
SKIP_LINES = "15"
# the assertion of test_alert is gone: `fewer assertions`, a pure deletion after line 11
FEWER = OLD.replace('    assert client.outbox == ["owner"]\n', "")
FEWER_LINES = "after 11"
NEW_FILE = "tests/test_new.py"
NEW_TEXT = "def test_new():  # AC-007.1\n    assert 1\n"
SPEC_MD = f"docs/specs/{SPEC}/spec.md"


def sha(content: str | bytes | None) -> str:
    raw = b"" if content is None else content if isinstance(content, bytes) else content.encode()
    return hashlib.sha256(raw).hexdigest()


def encoded(content: str) -> str:
    """The `proposal` of a refusal item: base64(zlib(raw))."""
    return base64.b64encode(zlib.compress(content.encode())).decode()


def decoded(text: str) -> bytes:
    return zlib.decompress(base64.b64decode(text))


def bound_text(text: str, file: str, lines: str, digest: str) -> str:
    return f"{text} ({file}, lines {lines}, sha256 {digest})"


def person_answer(world, text, content, lines, *, file=FILE, record=True, write_file=True, unit="spec-007.1", blob=None):
    """Commit a bound answer line for `content` of `file` on the branch, with `content` in the file (or the file removed when
    `content` is None), and record the commit as `cplat dispatch answer` does. Returns the commit and the full line text."""
    full = bound_text(text, file, lines, sha(content))
    path = world.root / SPEC_MD
    meta, body = spec.load(path)
    spec.save(path, meta, spec.add_changelog(body, f'answer to the stop of {unit} approved by the user: "{full}"'))
    if write_file:
        if content is None:
            (world.root / file).unlink()
        else:
            (world.root / file).parent.mkdir(parents=True, exist_ok=True)
            (world.root / file).write_text(content)
    git(world.root, "add", "-A")
    git(world.root, "commit", "-qm", f"docs(spec): answer to the stop of {SPEC} about {file}")
    commit = git(world.root, "rev-parse", "HEAD")
    if record and blob:
        try:
            answer_records.record(testdiff_defer.repo_slug(world.root), SPEC, commit, unit, full, file=file, sha256=sha(content),
                                  lines=lines, verdict="approve", blob=blob)
        except TypeError as e:
            raise AssertionError(f"answer_records.record takes no lines, verdict and blob yet: {e}") from e
    elif record:
        answer_records.record(testdiff_defer.repo_slug(world.root), SPEC, commit, unit, full)
    return commit, full


class Soft(dict):
    """A record whose missing key reads as None, so that a key the product does not write yet fails the assertion on it
    (missing behaviour) and not with a KeyError (a broken test)."""

    def __missing__(self, key):
        return None


def soft(items):
    return Soft(items) if isinstance(items, dict) else [Soft(i) for i in items]


def refusals(world):
    return soft(world.run_items("deferred_test_refusals"))


def read(path):
    return path.read_text() if path.exists() else None


def question(file, why, reason, summary, digest, lines):
    return f"Approve this change of {file}, lines {lines} ({why}; {reason}; {summary}; sha256 {digest[:12]})? (suggested: approve)"
