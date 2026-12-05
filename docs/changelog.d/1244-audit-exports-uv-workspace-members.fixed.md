**The Python audit covers every uv workspace member, not only the root project (#1244).** `devbox run audit` and `devbox run deps-findings` in the Python service and library templates exported `uv.lock` without `--all-packages`. In a uv workspace whose root declares no dependencies, the export held nothing, so the members' packages were never audited. Now the recipe adds `--all-packages --no-emit-workspace` when `pyproject.toml` has `[tool.uv.workspace]`, as the devbox hook already does. **Action:** existing Python repos get it with `/platform:update`.

Caused by: #936
