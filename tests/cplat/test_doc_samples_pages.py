"""Spec 225 (PR 1): the fast suite runs every `fast` block of the reader pages (AC-225.2).

One test per page that has `fast` blocks; a failing block prints its `FAIL <page>:<line>: <reason>` line.
No network: the runner closes the proxy and shims `gh`.
"""
import sys

import pytest

from system_fixtures import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import docsamples  # noqa: E402
import docsamples_run  # noqa: E402

PAGES = [p for p in docsamples.reader_pages() if any(b.marker == "fast" for b in docsamples.blocks(p))]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_fast_blocks_pass(page):
    rel = page.relative_to(ROOT).as_posix()
    results = docsamples_run.run_page(page, mode="fast", env=docsamples_run.Env(root=ROOT))
    failures = [f"FAIL {rel}:{r.block.line}: {r.reason}" for r in results if not r.ok]
    assert not failures, "\n".join(failures)
