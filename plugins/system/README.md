# system plugin

Spec-driven features across a system's components, run in its **system** repo ([ADR-026](../../docs/adr/026-feature-specs.md)): `/system:new` creates the system; `/system:spec` writes the system spec (criteria `AC-<NNN>.<n>`, your answers, your approval); `/system:plan` assigns every criterion to a component repo, in dependency order, with the contract between them ([ADR-011](../../docs/adr/011-multi-repo-plan-format.md)); `/system:ship` ships every repo unattended through its own `/component:ship`, in plan order ([ADR-042](../../docs/adr/042-product-ship-coordinates-repo-ships.md)).

After phase `plan`, `/system:ship` runs `cplat system ship drive`, a detached driver that starts no model, and waits with `cplat system ship wait` ([ADR-129](../../docs/adr/129-a-system-ships-mechanical-loop-runs-in-cplat.md)); `CPLAT_SYSTEM_DRIVER=0` brings back the loop in the session (`references/ship-loop.md`).

`references/` holds the parts of `/system:ship` and `/system:spec` that only one path needs (the gitops entry, listing and tracking specs); the command reads them on demand (`${CLAUDE_PLUGIN_ROOT}/references/…`).

## Agents

| Agent | Model | Purpose |
|---|---|---|
| `planner` | opus | Writes `docs/plan/<spec_id>.md`: criteria per repo, order, contract (ADR-011/026) |

## Commands

| Command | Purpose |
|---|---|
| `/system:new <manifest>` | Create a system from a manifest: the system repo with its `system.yaml` plus every component repo, a library too |
| `/system:status [--context C]` | One row per component, one column per environment: pinned version, CI state, Argo sync/health (a scaled instance shows `replicas <n> (<min>–<max>)`, `?` when the cluster cannot be read), then a Backups section and a Resource versions section (pin, major and upgrade state per resource and environment) |
| `/system:autonomy show \| set <env> <level> [flags] \| pause \| resume \| undo <event> \| approve <repo>#<n>` | Optional, off by default: show and change what an engine may do per environment (`cplat system autonomy`); lowering and pausing act at once, a higher level after the pull request merges. See [autonomy.md](../../docs/autonomy.md) |
| `/system:set --env <name> …` | Change a system-wide setting of one or more environments, including `--observability lgtm|none|off` and `--notify <to>=<SECRET>|off` (alert targets; the secret is set with `gh secret set`) (`cplat system set`, one `--env` group per environment); one PR |
| `/system:restore <env> [--backup <name\|latest>] [--replace] [--confirm prod]` | Restore an environment from a Velero backup |
| `/system:explore <topic \| #issue>` | Optional, read-only conversation before the system spec: it ends in a DECIDED block that `/system:spec` takes; writes nothing |
| `/system:spec <desc>` · `approve <id>` · `--amend <id> <change>` | System spec in `docs/specs/<NNN>-<slug>/spec.md`; asks you its open questions and for approval |
| `/system:spec [--all\|show <id>\|done <id> <repo>\|abandon <id>]` | System specs and plan progress |
| `/system:plan <id> [--no-merge]` | Planner, then `docs/plan/<spec_id>.md` validated by `plan-check` (every criterion assigned, topo order), then the plan PR merged on green CI (`--no-merge`: left for review) |
| `/system:release` | Release every component of the system in parallel, each in its own clone, through `cplat system release` and `cplat system release wait`; one report (spec 237) |
| `/system:ship <id> [--max N] [--context C]` | Unattended: spec and plan PR merged on green, then every repo through its own `/component:ship` in plan order, until `dev` runs every build with passing smoke |
