# Live usage in Grafana

This page is for anyone who wants to watch the tokens and cost of unattended runs as they happen, or to see running sessions in a terminal. Both views are optional and show activity only.

## Live usage in Grafana (optional)

`cplat headless` and `cplat platform runs benchmark` can turn on Claude Code's own OpenTelemetry export for the sessions they start, so tokens and estimated cost show up live, per run, model and day. The run store stays the [system](GLOSSARY.md#system) of record: phases, roles and the figures in `cplat platform runs report` always come from the transcripts ([run records](run-records.md#token-usage-and-cost)).

- **Explicit endpoint:** `export CPLAT_OTLP_ENDPOINT=http://localhost:4318`, or `telemetry: {endpoint: …}` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml`. It must be local (`localhost`, `127.x`, `::1`, `*.localhost`, a [cluster](GLOSSARY.md#cluster) `*.svc` name). A remote backend needs `telemetry: {allow_remote: true}` (or `CPLAT_OTLP_ALLOW_REMOTE=1`); without it the endpoint is refused with one line.
- **The observability setting:** when the [system repo](GLOSSARY.md#system-repo) has `observability: {ui: lgtm}` and a kube context is set (`telemetry: {context: k3d-<app>-local}` or `CPLAT_KUBE_CONTEXT`), cplat port-forwards to the local Grafana stack for the session. The context is never guessed. Grafana gets a **Claude Code usage** dashboard: tokens and cost per run, per model, per day, and the coordinator's share.
- Nothing configured means telemetry stays off, with no output and no delay. An unreachable backend shows one warning and never changes the run's result.
- cplat forces every content switch off (`OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_DETAILS`, `OTEL_LOG_TOOL_CONTENT`, `OTEL_LOG_ASSISTANT_RESPONSES`, `OTEL_LOG_RAW_API_BODIES`), even if your shell sets them. Only metrics are exported (no events, logs or traces): counts, model, cost, the attributes `cplat.run_id`, `cplat.kind`, `cplat.repo` and `cplat.platform_version`, and the attributes Claude Code always attaches without a switch (`user.id`, `user.email`, `organization.id`, `terminal.type`). Every attribute that has a switch (session id, account UUID, version, entrypoint, repository) is turned off, and your own `OTEL_*` variables (endpoints, headers, exporters) do not reach the session. Because the always-attached identity leaves the machine, the endpoint must be local unless `allow_remote` is set.
- After a run with telemetry, the record gets `usage.otel`: the OTel totals queried by run id and their difference from the transcript totals per token type. Use it to check the transcript counting.

## Watching runs live (optional)

To see running sessions, their status and a way to step in while a run works, you can use [dot-agent-deck](agent-deck.md) next to the platform. It is optional and only shows activity: outcomes, costs and gates still come from the run store, CI and the ship gates.
