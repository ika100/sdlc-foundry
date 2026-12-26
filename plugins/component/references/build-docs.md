# Build: the docs step

Read from `/component:build` Phase 4 (step 6) when `agents.docs-writer` is present. Spec 261.

1. `cplat spec docs <id> --json`. `none` → one line `docs step: none — <reason>` in the phase summary, and stop here, because the spec asks for no docs.
2. `needed` → `cplat component build docs <id> --start --json` (it exports `docs/openapi.json` where the repo can, and returns the brief).
3. **docs-writer** (`agents.docs-writer`, `model: "sonnet"`): `<project-map>`, the brief verbatim, `SPEC_DIR`. Then `cplat platform runs agent spawned docs-writer`.
4. `cplat component build docs <id> --check --json`. `FAIL` → the docs-writer once more with the FAIL lines only, then `--check --json` again, because the check names exactly what to repair. A second `FAIL` → `cplat component build docs <id> --restore`, so that the build goes on with the docs as they were.
5. **reviewer** (`agents.reviewer`, `model: "sonnet"`) in `**Docs mode.**`: `SPEC_DIR` and `DOCS CHECK` (the last `--check --json` output, or `restore` after `--restore`). Then `cplat platform runs agent spawned reviewer`.
6. Commit `docs(spec): docs step of <spec_id>`, then `cplat platform runs phase build:image`, because the step's measured cost ends there.

The step never fails the build, because the docs are no criterion: a restored or deviating result is listed in `verification.md` and the PR.
