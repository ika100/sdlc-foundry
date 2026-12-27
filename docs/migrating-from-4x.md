# Moving a 4.x repo to 6.0

This page is for you if a repo of yours still runs the 4.x platform. The 6.0 platform cannot update a 4.x repo itself: you move it in two steps, first to the last 5.x release (`v5.42.2`), then to 6.0.

## The path to 6.0

1. Update the plugins: run `/plugin marketplace update`, then restart Claude Code. The `app` and `gitops` plugins no longer exist in 6.0; the next step switches your settings.
2. In each 4.x repo, run the 5.x migration with the platform at the last 5.x tag, and merge its pull request:

   ```
   CPLAT_REF=v5.42.2 cplat platform update --migrate
   ```

   For many repos at once: `CPLAT_REF=v5.42.2 cplat platform fleet update`. It opens one PR per repo.
3. With the 6.0 platform, run in the same repo:

   ```
   cplat platform update --migrate
   ```

   For a [component](GLOSSARY.md#component) repo that is all; `/platform:fleet update` does it across all of them.

   A [system repo](GLOSSARY.md#system-repo) that installs its own operators also moves them to a [cluster](GLOSSARY.md#cluster) repo. The command then runs twice, and you merge pull requests and bootstrap the cluster repo in between: follow [Moving an existing cluster](CLUSTERS.md#moving-an-existing-cluster). A fleet update skips such a repo and opens no PR for it.

   In a fleet update, a repo that is still on 4.x is listed as failed with the line `6.0 cannot update a 4.x repo`, gets no PR, and every other repo is updated as before.

A major release migrates only from the previous major. A repo that is further behind steps through the last release of each major in between, using `CPLAT_REF=<tag>` for each step.

## Migrating from 4.x to 5.0

5.0 renames every command after the thing it acts on (`/component:ship` instead of `/svc:ship`), replaces `app.yaml` and `services.yaml` of a [system](GLOSSARY.md#system) by one file, `system.yaml`, and splits the plugins by noun. The 4.x command names no longer exist in 6.0. The full old-to-new table is below and in [CHANGELOG.md](CHANGELOG.md).

**One command per repo.** In each repo (a system's GitOps repo or a [component](GLOSSARY.md#component) repo), the `v5.42.2` migration is `CPLAT_REF=v5.42.2 cplat platform update --migrate`. It works on a review branch and ends in one commit. For a [system repo](GLOSSARY.md#system-repo) it:

1. converts `app.yaml` and `services.yaml` into `system.yaml` (owner from `.copier-answers.yml` or the `origin` remote), writes it, and deletes the two old files. The comments of the old files are not carried over;
2. updates the template files and `devbox.json` as `/platform:update` always does;
3. renders again with the 5.0 renderer and compares the result with what the frozen 4.7 renderer produced from the old files before anything changed. **The two must be byte-identical.** The report prints the number of files compared. Any difference restores the tree, deletes the branch, lists the differing files and exits 1: nothing is changed, and you can report it with `/issue:report`;
4. switches the plugins in `.claude/settings.json`: adds the noun plugins, removes `app@sdlc-foundry` and `gitops@sdlc-foundry`, and keeps every entry of yours.

A component repo only gets steps 2 and 4. `cplat platform update --migrate --dry-run` prints the whole plan and the new `system.yaml` and changes nothing. On an already migrated repo `--migrate` just runs the normal update and says `already migrated`. Without `--migrate`, the update refuses on a 4.x repo, and the renderer says `not migrated to 5.0`.

**Many repos.** `CPLAT_REF=v5.42.2 cplat platform fleet update` (`/platform:fleet update`) does the same across all your repos. It runs `--migrate` where a repo is below 5.0 and opens one PR per repo. It merges the PR on green CI when the proof above held (for a system repo), or for a component repo. A repo that failed is listed with the first line of the error and gets no PR.

**Keys that cannot be converted.** A key without a place in `system.yaml` stops the migration before anything changes, with one line per key (`app.yaml: addons.redis (...)`). Fix it by hand and run the command again:

- `owner` missing: there is no `github_org` answer and no `origin` remote; add the owner to `.copier-answers.yml` or set the remote.
- Any [resource](GLOSSARY.md#resource) under `addons:` but `postgres` and `observability`. Also other top-level keys, unknown [environment](GLOSSARY.md#environment) names, and per-environment values for an environment the service does not run in: remove them or move them into the service's own package. 5.0 supports one database resource named `postgres`.
- A `version` of the database that differs by environment: pick one.
- A service entry from before v2 without `port` or `probes`: complete it, or import it with `/component:add <name> --from-k8s`.

Host templates change their placeholders: `{service}` is `{component}` and `{app}` is `{system}`.

**The plugin switch.** After the migration, install the new plugins and restart Claude Code. Run `/plugin marketplace update`. Then run `/plugin install system@sdlc-foundry`, and likewise for each other noun plugin. `app@sdlc-foundry` and `gitops@sdlc-foundry` no longer exist in 6.0. The command `/platform:doctor` warns while a repo still has the old files or the old plugins. For the old files it prints the two-step path (`CPLAT_REF=v5.42.2 cplat platform update --migrate`, merge its PR, then `cplat platform update --migrate`) as the fix; for the old plugins it names the entries to delete from `enabledPlugins`.

### What moved where

| Layer | 4.7 feature | Acts on | In 5.0 |
|---|---|---|---|
| What it is | `/shared:new-app` | System and its components | `/system:new` |
| | `/shared:new-service` | Component (a System with `--gitops`) | `/component:new` |
| | `/gitops:compose` | Component in a System | `/component:add` · `/component:set` · `/component:remove` |
| | `/gitops:addon add postgres` | Resource | `/resource:add` |
| | `/gitops:addon add observability` | Environment property | `environments:` in system.yaml |
| | contract check (planned) | API | `/api:list` today; the contract check is not built yet |
| Where it runs | `/gitops:promote`, digest check | Instance, next Environment; Release for prod | `/instance:promote --to` |
| | `/gitops:secret` | Instance | `/instance:secret` |
| | `/shared:status` | every Instance of a System | `/system:status` |
| | the 4.7 smoke command (cplat smoke), deploy gate | Instance | `/instance:verify` |
| | `promotion:`, Kyverno policies | Environment rules | `environments:` in system.yaml |
| Delivery | `/shared:triage`, `/shared:report-issue` | Issue | `/issue:triage` · `/issue:report` |
| | `/app:spec`, `/svc:spec` | Spec of a System or a Component | `/system:spec`, `/component:spec` |
| | `/app:plan`, `/svc:plan` | Plan | `/system:plan`, `/component:plan` |
| | `/svc:build`, `/svc:verify` | Criterion, Test, Verification | `/component:build` · `/component:verify` |
| | `/svc:ship`, `/app:ship`, budgets | Run | `/component:ship`, `/system:ship` |
| | `/svc:quick-task`, `/svc:fix-bug` | Run without a spec | `/component:fix` |
| | `/svc:release` | Release | `/component:release` |
| Feedback | run records, agent metrics, weekly retro | Runs as data; proposals as Issues | `/platform:runs` · `/platform:retro` |
| | alert poll, smoke failures | Instance → Issue | automatic |
| Platform | `/shared:doctor`, `/shared:update-service`, `/shared:fleet` | your setup, repo skeletons | `/platform:doctor` · `/platform:update` · `/platform:fleet` |

### The model in 4.7

![The domain model as built in 4.7.0](img/model-today.svg)

As built in 4.7.0, in the platform's own names:

- **Composition was solid.** The 4.7 concepts in the table below each had a file, a schema and an identity. The work was naming, not structure.
- **Names drifted in four places:** one thing had three names; the services file and the new-system manifest disagreed on service and component; database resources were also called `addons` or backing services; pin and image tag.
- **Environment was the gap.** Every delivery command works on this axis (pin, promote, smoke, status, alerts). Yet the list of environments was hard-coded in `render.py` and an environment's settings were spread over four keys in one file, per-environment maps in another and the overlay paths. Service × environment and database × environment had no names.
- **Three relations were missing:** which services use a library, which services provide or consume an [API](GLOSSARY.md#api) (only prose in the plan), and who owns what. 5.0 adds them.

| Concept today | Names in use | Defined in | Model noun |
|---|---|---|---|
| Product | product, app, application | system repo, `app.yaml`; `app:` in the new-app manifest | System |
| Service | service; component in the new-app manifest | `services.yaml` entry, generated or `external:` | Component |
| Shape | shape | `shapes.yml`, `.copier-answers.yml` | Component `type` + `lang` |
| Library | library | a `library-python` repo | Component, type library |
| Addon | addon, backing service | `app.yaml addons:`, `uses:` | Resource (postgres) or Environment property (observability) |
| Secret | secrets, secretRefs | `services.yaml`, External Secrets | Component config, per Instance |
| Environment | env, environment | `ENVS` in `render.py`; keys in `app.yaml`, `services.yaml`, overlays | Environment |
| Pin | pin, image tag | `overlays/<env>/<svc>/kustomization.yaml` | Instance version |
| Addon instance | (no name) | `addons/<env>/<addon>/` | Resource instance |
| Contract | contract | plan `## Contract`, prose | API |
