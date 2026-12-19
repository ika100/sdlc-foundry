---
description: "Change one or more environments in one PR. Usage: /system:set --env <env> <keys> [--env <env> <keys>]... (keys: --promote, --policy, --host, --operators, --observability, --notify)"
---

Run the platform script in the gitops-app repo. **Request:** $ARGUMENTS

A rule marked **Hard rule:** is never departed from. Any other rule is a practice: where its stated purpose does not apply, depart from it and name each departure and its reason in one line of your report.

Run `cplat` from the repo root, one call per Bash invocation. Read `cplat`'s output whole, never through `grep`, `head` or `tail`, because its last lines carry the decisions and fixes; use `--json` where offered.

```bash
cplat system set --env <env> <keys> --env <env> <keys> --pr
```

1. **Run** with `--pr`; ask nothing more. Make one call with one `--env` group per environment, never one call per environment, because that gives one PR and one rollout to wait for instead of one per environment. Errors name the key and the allowed values: show them and stop.
2. **Report** its output.
3. **Wait** once the PR is merged (the user decides; on request `cplat pr wait <pr> --merge`) with the wait the report prints: `cplat system wait --env <env> --env <env> --refresh`, one `--env` per environment that runs an app, none for those it says need no wait. It ends `READY:` (exit 0), `RED:` (exit 1: a sync error or `Degraded`; show its lines and stop) or `TIMEOUT:` (exit 2: rerun it, at most twice; after the third timeout escalate with cause `environment`: `cplat component ship escalate '<the TIMEOUT line>' --cause environment` inside a ship run, otherwise report the `TIMEOUT:` lines as an environment problem). Never write a polling loop on `kubectl`, `gh` or `cplat`, because the wait already polls and ends in `READY:`, `RED:` or `TIMEOUT:`.

Each `--env <env>` group takes `--promote`, `--policy`, `--host`, `--operators`, `--observability` or `--notify`. `--promote` takes `after-dev-smoke` or `manual` on staging, only `manual` on prod and nothing on dev. `--policy` takes `audit`, `enforce` or `off`. `--host` is a template with `{component}`, `{system}`, `{env}`. `--operators owner` hands the operators to a cluster repo; `install` removes the key, so the system installs them. `--observability lgtm` turns on the lgtm UI, `none` keeps the collector without a UI, `off` removes the block and is refused while it holds other keys. `--notify <to>=<SECRET>[,severity=<s>][,address=<a>]` adds an alert target, `--notify off` removes all.

Show the `gh secret set` step it prints, and never ask for or print the secret value, because a value in the chat is exposed.

Only `applications/` and `bootstrap/` change, because Argo CD reads the cluster state from there. **Hard rule:** never `kubectl apply`, because a manual apply drifts the cluster from git.

> If a platform template, script or command misbehaves (not the user's code), stop, summarize it in two lines and offer `/issue:report`. **Hard rule:** never file an issue without the user's OK, because the platform repository is public; the platform posts only `platform` escalations and milestone comments itself.
