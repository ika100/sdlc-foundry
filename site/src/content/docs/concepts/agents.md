---
title: "Agents and orchestration"
description: "Scripts do the deterministic work; agents orchestrate and ask before anything outward-facing."
sidebar:
  order: 8
---

Two layers:

1. **`cplat`**, a tested CLI grouped by noun (`system`, `component`, `api`, `resource`, `instance`, `issue`, `platform`) plus plumbing (`feedback`, `pr`, `budget`, `validate`, and more). Every command has `--dry-run` and a clear report (what it will do, what it did, how to undo).
2. **Slash commands and agents**, thin prompts that run the script, show you the preview, and relay the result. Orchestration commands (`/component:spec`, `/component:plan`, `/component:build`, `/component:fix`, `/component:release`, and the unattended `/component:ship` and `/system:ship`) spawn specialised agents (product manager, architect, coder, tester, security, deployment, release) in phases, routed by [shape](/sdlc-foundry/reference/glossary/#shape).

![The delivery loop from issue to spec, plan, red tests, code, verification, pull request and dev, then back through feedback loops](/sdlc-foundry/img/diagrams/sdlc-loop.svg)

Runs are lean by default:

- A headless session starts its coordinator on Sonnet. `--model` or `coordinator_model` in `.platform-settings.yml` or `~/.config/sdlc-foundry/settings.yml` changes it; a full model ID such as `claude-sonnet-4-5` pins it, and any other value is refused. The subagents follow their alias, which Claude Code resolves: pin them with `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` and `ANTHROPIC_DEFAULT_HAIKU_MODEL`. The architect and reviewer keep their own model.
- `cplat pr open` commits, pushes and opens the pull request in one step.
- `cplat quiet <script>` prints one line for a passing check. A failing check gets a compact summary, not a raw log tail.
- Agents get a brief with their criteria and task instead of rereading the whole [spec](/sdlc-foundry/reference/glossary/#spec).

The platform's recorded end-to-end run, from an empty folder to two [components](/sdlc-foundry/reference/glossary/#component) in prod, cost USD 12.93 in tokens in December 2026 (list prices, [performance record](/sdlc-foundry/reference/performance/)). An older benchmark from October 2026 measured a small change at about $0.15 and a full build at about $1.26. Run records feed a weekly retro (`cplat platform retro`) that proposes the next specs from evidence.

Runs are also bounded:

- One budget covers a whole run tree: 180 minutes, 60 invocations, 6 reruns and $15 per ship (`--budget` changes it).
- A run that fails twice in an equivalent way stops instead of trying a third time. It leaves a recovery snapshot, and `cplat budget` shows what is left.
- In fix rounds `cplat validate` runs only the checks a change can affect. The final gate and the pull request CI stay full.
- With `CPLAT_OTLP_ENDPOINT` or `telemetry:` set, a run can export usage metrics (never prompts or tool content) to OpenTelemetry. Only local endpoints work unless `allow_remote` is set. The lgtm stack ships a Claude Code usage dashboard.

Details: [Unattended delivery](/sdlc-foundry/guides/unattended-delivery/).

Every agent uses `devbox run <recipe>` and never calls tools directly. It pushes only feature branches, never to `main`. It asks before anything your command or an approved spec does not cover, above all what touches a [cluster](/sdlc-foundry/reference/glossary/#cluster). It stops and offers `/issue:report` when a platform template or script misbehaves. The full model, including phases and context hand-offs, is in [the agent model](/sdlc-foundry/guides/agents/).
