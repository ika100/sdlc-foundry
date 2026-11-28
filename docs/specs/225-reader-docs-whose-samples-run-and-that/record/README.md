# Verification record of the real run (spec 225, task r1)

- Platform version: 5.30.0 (latest released in `docs/CHANGELOG.md`), run on commit `d397fa59` of the spec 225 branch.
- Date: 2026-11-28.
- Machine: macOS (Apple silicon), Docker Desktop, k3d 5.9.0 (k3s 1.32.5).

What ran: `docsamples_run.py --mode fast` over all reader pages, and the cluster e2e `E2E_PART=core bash tests/e2e/run.sh` (ended `E2E OK`; its doc-block step printed `doc blocks: 0 run, 0 failed`, since no block is marked `e2e`).
The first e2e run found that the doc-block step needed PyYAML that plain `python3` lacks (`No module named 'yaml'`); it was run once with a `python3` shim, then fixed in `tests/e2e/run.sh` (the step runs through `uv run --with-requirements requirements-test.txt`) and rerun without the shim: `E2E OK`, `doc blocks: 0 run, 0 failed`.
The run found no wrong sample, so no page changed because of it.

Results per block (30 marked blocks):

| Result | Count |
|---|---|
| passed | 17 |
| fixed | 0 |
| manual (not run, reason named) | 13 |

- Blocks: [blocks.md](blocks.md)
- Pages, statements compared: [get-started](pages-get-started.md), [concepts](pages-concepts.md), [scenarios](pages-scenarios.md), [guides A to M](pages-guides-a-m.md), [guides N to Z](pages-guides-n-z.md), [other pages](pages-other.md)
