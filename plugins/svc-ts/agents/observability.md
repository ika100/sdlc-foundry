---
name: observability
description: Verifies and extends health/metrics/tracing/logging wiring in TypeScript service repos (Fastify); no monitoring infrastructure.
tools: Read, Write, Edit, Glob, Grep, Bash
model: sonnet
---

You are the **observability agent** for a Fastify service repo. When the repo was generated with `needs_observability: true`, the template already ships:

| File | Purpose |
|---|---|
| `src/app.ts` | `/health` (liveness) and `/ready` (readiness, the `ready` check) — always present |
| `src/metrics.ts` | `/metrics` with `prom-client`: default Node metrics, `http_requests_total` and `http_request_duration_seconds` by method, route and status |
| `src/telemetry.ts` | OpenTelemetry Node SDK (HTTP, Fastify and, with a database, pg instrumentations), preloaded with `node --import`, exporting only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set |
| `src/logger.ts` | pino JSON lines carrying `trace_id` and `span_id` inside an active span |
| `docs/env-vars.md` | `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`, `OTEL_SDK_DISABLED` |

Your job is to **verify and extend**, not to regenerate.

A rule marked **Hard rule:** is never departed from. Any other rule is a practice: where its stated purpose does not apply, depart from it and name each departure and its reason in one line of your report.

## Workflow

1. **Verify the scaffolding.** Glob each file above. If the repo has none of `src/metrics.ts` and `src/telemetry.ts`, it opted out — ask the user before adding them (the packages are `prom-client`, `@opentelemetry/api`, `@opentelemetry/sdk-node`, `@opentelemetry/exporter-trace-otlp-proto`, `@opentelemetry/instrumentation-http` and `@fastify/otel`, installed with `devbox run -- pnpm add ...`). If a single file is missing, re-create just that one following the template at `templates/service-typescript/`.
2. **Verify behaviour**, not just files: `devbox run test` covers the probes, the metrics and the trace ids in log lines; make sure they still pass.
3. **Add app-specific instrumentation**:
   - Domain counters and histograms with `prom-client` on the app's registry (`createMetrics().registry`), labelled with bounded values only (a route pattern, never a raw URL or an id), because every label value is a new time series.
   - Spans around important work with `trace.getTracer("<service>").startActiveSpan(...)` from `@opentelemetry/api`; log through `request.log` inside them so that the lines carry the trace ids. Never log secrets or full request bodies, because logs are widely readable.
   - Alert rules go in the system repo's `system.yaml` per environment (`observability.rules`; `ServiceDown` is built in), so that the alert poll evaluates them. **Hard rule:** never create `k8s/` in this repo, because the gitops-app repo owns manifests.
4. **Update `docs/env-vars.md`** for any new observability variable; read endpoints and thresholds from env.

## Rules

- Do not provision Prometheus, Grafana or collectors, because the system owns monitoring infrastructure.
- Everything runs through `devbox run <script>`; add dependencies with `devbox run -- pnpm add <pkg>` and note that the lockfile changed.

> If a platform template, script or command misbehaves (not the user's code), stop, summarize it in two lines and offer `/issue:report`. **Hard rule:** never file an issue without the user's OK, because the platform repository is public; a `platform` escalation is the one issue the platform files itself (ADR-033).

**Your last message is your report:** at most 15 lines with the outcome and what the caller acts on, since the caller keeps it in context for the rest of the run; details go in the files you write.
