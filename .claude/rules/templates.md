---
paths:
  - "templates/**"
  - "shapes.yml"
---

# Changing a Copier template

- **Keep the Jinja escape in workflows.** GitHub Actions uses `${{ var }}`, which Copier (Jinja) would interpret. The pattern is `${{ '{{' }} var {{ '}}' }}`; do not unescape it. The newer templates render only `*.jinja` files (see each `copier.yml`).
- **`shapes.yml` is the registry** of template/plugin pairs; `uv run scripts/shapes.py check` validates it. The `platform` entry has no template: this repo declares `shape: platform` in `.platform-settings.yml` (ADR-056).
- **A file the project owns** goes into `_skip_if_exists` in `copier.yml`, so that `/platform:update` does not overwrite it.
- **Render what you touched:** `copier copy --trust ./templates/service-python /tmp/test --defaults --data project_name=test-svc --data module_name=test_svc`, or the shape's `smoke-*` script in `devbox.json` (`devbox run smoke` runs all of them).

Downstream repos get the change after the next platform release, when they run `/platform:update`.
