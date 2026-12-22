# component

The commands that work on one component (a service, a website or a library) and on the `components:` of a system. Version 1.0.0 (platform 5.0).

| Command | What it does |
|---|---|
| `/component:new <name> <description> [--type T] [--lang L] [--system OWNER/REPO]` | Create a component repo from its template (default `service`/`python`) |
| `/component:add`, `set`, `remove` | Edit `components:` of `system.yaml` in a gitops-app repo; one PR; `--provides NAME[:TYPE]` and `--consumes NAME` declare the APIs of one component (`openapi`, `grpc`, `graphql`, `events`); `/component:spec` publishes the spec as a draft PR for review (`set <component> --instance <env> --replicas <n>` changes one instance; `--replicas` is refused on a component or instance with a `scale`, which is edited in `system.yaml`; `add --schedule "<cron>"` writes a scheduled component (a CronJob), `set --schedule` changes its cron, and `set <component> --instance <env> --suspend` or `--resume` pauses or restarts it; `set --migrate "<arg> …"` runs a command before every rollout and `--migrate off` removes it, and `add` writes `migrate: [alembic, upgrade, head]` for a Python component with migrations that uses a database) |
| `/component:explore <topic \| #issue>` | Optional, read-only conversation before the spec: you decide behaviour and constraints, it ends in a DECIDED block that `/component:spec` takes; writes nothing |
| `/component:spec [<description> \| --amend <id> <change> \| approve <id> \| --from-plan <plan> \| --all \| index \| migrate]` | Write, amend, approve or list feature specs |
| `/component:plan <spec-id>` | Architect writes `design.md` and `plan.md` |
| `/component:build <spec-id>` | Failing acceptance tests, coders, quality/tests/security, verification, PR |
| `/component:verify [<spec-id>]` | Check the code against a spec; writes `verification.md` |
| `/component:ship <spec-id> [--no-merge] [--here]` | Plan, build, PR, merge after green CI, wait for dev, unattended; an interactive session hands the run to its own headless process and only waits and reports, `--here` keeps it in the session |
| `/component:fix <description>` | Bug or small change: coder, quality, tester, PR |
| `/component:check` | Read-only quality and security audit |
| `/component:release` | Gates on the commit staging runs, tag it, then changelog and next development version in a follow-up PR |

`references/` holds the rare branches and late-phase templates the build, ship, spec, fix and release commands read only when that path happens (`${CLAUDE_PLUGIN_ROOT}/references/…`), so the command files stay small in the coordinator's context. The agents stay in `svc`, `svc-java`, `svc-go`, `svc-ts`, `svc-dotnet`, `web` and `shared`; the `cplat` launcher comes from `shared`, so keep it enabled.
