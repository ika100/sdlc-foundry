#!/usr/bin/env python3
"""A feat or breaking PR that changes platform code states its docs (spec 289).

  check-docs-required.py            reads PR_TITLE, PR_BODY, BASE_SHA and HEAD_SHA from the environment

The PR changes a reader page (README.md, a guide under docs/, a site page) or its description carries the line
`Docs: none, <reason>`. The rule lives in scripts/cplat/pr_rules.py, the module `cplat platform pr-check` and
`cplat pr open` call too, so every caller gives one verdict and one message. Standard library only.
Without site/scripts/sync-docs.mjs (the reader-page list) the rule cannot run, and the check fails (ADR-074).
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pr_rules", Path(__file__).resolve().parent / "cplat" / "pr_rules.py")
pr_rules = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_rules)


def main() -> int:
    readers = pr_rules.reader_paths(".")
    if readers is None:
        print("ERROR: docs: the reader-page list site/scripts/sync-docs.mjs is missing, so the docs rule cannot run")
        return 1
    base, head = os.environ["BASE_SHA"], os.environ["HEAD_SHA"]
    err = pr_rules.docs_error(os.environ.get("PR_TITLE", ""), os.environ.get("PR_BODY", ""),
                              pr_rules.changed_files(".", base, head), pr_rules.added_files(".", base, head), readers)
    if err:
        print(f"ERROR: {err}")
        return 1
    print("OK: docs rule satisfied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
