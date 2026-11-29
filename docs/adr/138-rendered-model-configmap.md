# ADR-138: Rendered model configmap

**Status:** Proposed (2026-11-29)

## Context

The ai-ops engine must read the whole system model (schema 2) from the cluster, not only `autonomy.json` from git (ADR-063 decision 2). The gitops repo runs `render.py` alone (no `cplat` in pin-dev and pin-staging), so the renderer cannot call `cplat model show`, and `model.py` cannot ship next to it.

## Decision

render.py also writes the whole schema 2 model as ConfigMap ai-ops/ai-ops-model, built by a port held equal to cplat model show --json by test; it extends ADR-063 decision 2

## Consequences

- `render.py` carries a port of the model builder; tests keep its `model.json` equal to `cplat model show --json` (with `LOCAL_HTTP_PORT` unset). Every change to `model.build` or `Model.to_dict` must change the port too.
- Local URL port (8088) and component shapes (`SHAPE_OF` table) are fixed so a render is the same on every machine.
- Removing `engine` deletes the ConfigMap (deletion finalizer on its Application); the split form leaves it without `preserveResourcesOnDeletion`.
- The first owning environment per shared cluster holds the ConfigMap. Two systems with an `engine` in one cluster would both own `ai-ops/ai-ops-model`; out of scope (#265/#268).
- Detail: docs/specs/226-the-gitops-render-writes-the-system/design.md.
