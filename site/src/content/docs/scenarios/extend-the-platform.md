---
title: "Extend the platform"
description: "Add a new language shape, a resource or an agent through the documented contracts."
---

**Situation.** Your team uses Rust or Kotlin, or needs a [resource](/sdlc-foundry/reference/glossary/#resource) type the platform does not have, such as a search engine.

## A new shape

A [shape](/sdlc-foundry/reference/glossary/#shape) is a registry entry plus a template plus a plugin:

1. Add the entry to `shapes.yml` (id, plugin, template, deployable, detection, runtime defaults: port, probes, numeric user, volumes, resources, metrics path).
2. Create `templates/<shape>/` (a Copier template with the same `devbox` recipes as the other shapes: `quality`, `test`, `security`, image build).
3. Add a plugin with coder, tester, deployment, observability and release agents, or reuse an existing plugin.
4. Add the shape to both lists of `scripts/detect-shape.sh`: the template path in `.copier-answers.yml` and the sniff rule.
5. Run `uv run scripts/shapes.py check` (the contract: registry, templates, plugins and the requirements table agree) and add a smoke job.

Step-by-step with the contract: [Adding a new shape](/sdlc-foundry/guides/add-a-shape/).

## A new resource

Resources are declared under `resources:` in `system.yaml` and implement a **connection contract** (the Secret and [environment](/sdlc-foundry/reference/glossary/#environment) variables [components](/sdlc-foundry/reference/glossary/#component) receive). Add the type to `RESOURCE_TYPES` in `templates/gitops-app/scripts/render.py` plus a manifest function, tests in `tests/cplat`, and an ADR. Components never learn the implementation, so it can later be swapped (a spike evaluated kro this way; see [ADR-020](/sdlc-foundry/reference/adr/020/)).

## An agent or command

Write `plugins/<name>/agents/<agent>.md` or `commands/<command>.md` with front matter. Keep `description` to 260 characters at most, because it is loaded into every session. Bump the plugin version in `plugin.json` and the marketplace. Keep commands thin: they should run a tested script and relay its output.

## Contribute it back

Follow [Contributing](/sdlc-foundry/community/contributing/): conventional commit titles, tests, a changelog line and an ADR for design changes. CI runs the registry contract, every template smoke test and the end-to-end test.
