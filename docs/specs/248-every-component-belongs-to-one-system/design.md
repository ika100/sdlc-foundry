# Design — 248 Every component belongs to one system, one system per repo

## Decisions

1. **The rename is one atomic task first (t1), and every other task builds on `system`.** The shape id `gitops-app` is compared as a literal in about 70 `cplat` modules and 170 test files, and `templates/gitops-app/` is read by path in CI, the e2e scripts, the site generator and the PRD table that `shapes.py check` holds. A half-done rename cannot pass its own checks. So t1 moves the folder (`git mv templates/gitops-app templates/system`), changes the registry id and every comparison, path and message, and updates the tests in one pass. The other tasks then edit `templates/system/...` and compare `"system"`.
2. **Old ids found in a repo are read as `system`. Given as input, they are refused (A6).** The registry entry gets `formerly: {ids: [gitops-app], copier_src: [templates/gitops-app]}`. `shapes.canonical(sid)` maps a former id to its current one. It is applied where the platform reads stored values: the `.platform-version` stamp (`core.read_stamp`), a spec's `shape:` (`spec.py` when it loads a spec), plan entries (`plan.py` in the template and `appship_state.plan_repos`), and `.copier-answers.yml` `_src_path` (detection, `compose.shape_of`, `newapp._is_repo`, `fleet.is_platform`). `shapes.get()` and every input path (`--shape`, `component new --type`, `adopt --type`, a new spec's `shape:` given by the person) keep exact ids only. So `gitops-app` given as input fails as an unknown shape and lists the valid ones (AC-248.8).
3. **The Kubernetes label `app.kubernetes.io/managed-by: gitops-app` and the repo topic `gitops-app` stay.** The label is a value in every rendered manifest, and Deployment selectors include it. Changing it would re-create workloads and break the byte-identical render proof of AC-247.9. It is not a doc, prompt or message, so it is outside AC-248.9. The topic stays by A7.
4. **Departs from note "The cluster template's renderer is a link to the system template's renderer, so the folder rename moves both":** `templates/cluster-gitops/scripts/system_render.py` is a byte copy that `scripts/sync-template-copies.py` keeps equal to the source. It is not a link. t1 points the script's `APP` at `templates/system/scripts`. Every task that changes `templates/system/scripts/render.py` (t3) rewrites the copy in the same task.
5. **Deployment is decided by the shape, never by the link file (AC-248.4).** `ship.deploy_targets(repo)` returns `gitops_apps(repo)`, unless the repo's shape resolves to a registry shape with `deployable: false`, in which case it returns `[]`. An unresolvable shape keeps its links, so test repos without `.copier-answers.yml` behave as today. Each place that today asks "is there a `.platform-app.yml`?" in order to deploy, pin, smoke, promote, release from staging or need `GITOPS_TOKEN` asks `deploy_targets` instead. The places that ask "which system?" keep `gitops_apps`: the doctor's listing check, the spec PR owner, the App repos and the notifier.
6. **"Nothing to deploy" has one definition:** a system whose `components` are all `type: library`. `model.Model.deploys` is `False` for it. `render.py` has its own copy of the rule, because it imports nothing from `cplat`. The renderer, doctor, status, the token check and `secret_needs` each print the line `nothing to deploy` once, and none of them warns about clusters, contexts, instances, pins or deploy secrets (AC-248.3).
7. **One system per repo is refused in two places, with one message (AC-248.5).** `gitops.find_app(repo, app)` raises when `applications/*/system.yaml` matches more than once, whatever `app` names. Every system, component, resource and instance command goes through it. `render.py main()` refuses before it renders, so `render`, `render-check`, `validate`, `quality`, `test-fast` and `ci` all stop. The system commands that glob `applications/*/system.yaml` themselves (`appship_state`, `appship_joint`, `explore`) call `find_app`. The system repo has no `devbox run check` recipe; the render refusal covers what AC-248.5 names. The `--app`/`--system <name>` options of the other commands stay accepted. They now select the only system or fail, and removing them is not part of this spec. The exception is `/component:add`, where `--system` changes meaning (A9).
8. **`/component:new` runs check, then create, then list (A2).** It checks the system repo (`systemrepo.check`) before anything else. It then creates and pushes the component repo, writes `.platform-app.yml` for every type, and opens the listing PR through the same function `/component:add --system` uses (`compose.add_remote`). `--no-github` makes no outward call: it skips the check and the PR, writes the link and prints the finishing `/component:add` command as a next step, with exit 0, because nothing failed. `/system:new` calls `component new` with the hidden `--in-system-new` flag. That skips the per-component check and PR, because the system PR lists every component at once (A3).
9. **`/component:add --system <owner>/<repo>` works from any directory.** It uses `--repo-dir` when that is a clone whose origin is the slug. Otherwise it clones the system repo into a temporary directory, runs the usual add there with `--pr`, prints the PR URL and deletes the clone. A value without `/` fails with one line that names `<owner>/<repo>`. A library is listed as `{type, lang, repo}`, which `render.py` already accepts. It needs no `deployable-service` topic.
10. **The split steps and the refusal of a repo with several systems live in `splitsteps.py`, called from `update.resolve`.** Spec 247 is not built, so `/platform:update --migrate` has no 6.0 path yet. This spec adds the refusal that AC-247.7 also requires ("a repo with more than one system is refused, naming the systems") together with the numbered steps (AC-248.6). It applies to every `/platform:update` of a system repo with several systems, `--migrate` and `--dry-run` included, because such a repo cannot render on 6.0. The build of 247 reuses `splitsteps.refusal(repo)` and does not add a second one.
11. **Unlisted components are reported, never guessed (AC-248.7, A11).** When the system repo cannot be read, the doctor shows an OK row "not checked" with the reason, and the fleet adds a line "not checked for <owner>". Neither warns falsely. Both leave the exit code as it is.
12. **AC-125.7 and AC-125.16 need no change.** `tests/e2e/cluster.sh` already renders two separate system repos. `/cluster:add --name` keeps working for a repo with one system. Its existing "holds several systems: pass --name" case is left alone, because the cluster repo is not a command of AC-248.5.
13. **One ADR records the repo model rule** (every component belongs to exactly one system, recorded in `.platform-app.yml`; one system per repo; the template and shape are called `system`). It outlives this spec: spec 247's migration, the Domain of ADR-150 and every later shape build on it. Create it with `cplat adr add every-component-belongs-to-one-system --decision "Every component belongs to exactly one system, recorded in .platform-app.yml; a system repo holds one system; the system repo's template and shape are called system"`. ADR-150 gets its own one-line addition in t9b.

## Modules

| Module | Responsibility | New / changed | Task |
|---|---|---|---|
| `shapes.yml`, `scripts/shapes.py`, `scripts/detect-shape.sh` | id `system`, template `templates/system`, `formerly`; `canonical()`; former `copier_src` detected as `system` | changed | t1 |
| `templates/gitops-app/` → `templates/system/` | the system repo template | moved | t1 |
| every `cplat` module with `gitops-app` | compares `"system"`, says "system repo" | changed | t1 |
| `scripts/cplat/systemrepo.py` | check, read and clone a system repo through `gh` | new | t2 |
| `scripts/cplat/gitops.py` | `find_app` refuses several systems; `SEVERAL_SYSTEMS` message | changed | t2 |
| `scripts/cplat/model.py` | `Model.deploys` | changed | t2 |
| `templates/system/scripts/render.py` (+ cluster copy) | refuses several systems; prints `nothing to deploy` | changed | t3 |
| `ship.py`, `smoke.py`, `comprelease.py`, `spec_chain*.py`, `nextbuild.py`, `tokens.py`, `shipcontext.py`, `secret_needs.py` | decide by `deploy_targets`; nothing-to-deploy needs no deploy secret | changed | t4 |
| `doctor.py`, `status.py` | `nothing to deploy` row/line; system listing row | changed | t5 |
| `newsvc.py`, `compose.py`, `newapp.py` | `--system` required; `add_remote`; libraries listed | changed | t6 |
| `fleet.py` | unlisted component lines | changed | t7 |
| `scripts/cplat/splitsteps.py`, `update.py` | refusal + numbered split steps; template path line | new / changed | t8 |
| prompts, plugin manifests, rules register | wording `system repo`; new `--system` rules | changed | t9a |
| user docs, domain model, ADR-150, changelog fragment | wording; 6.0 domain model; split guide section | changed | t9b |

## Contract

Messages are given exactly where a test may match them. `<…>` marks values that are filled in.

### Registry (AC-248.8)

```yaml
  - id: system
    plugin: system
    template: system
    deployable: false
    library: false
    detection:
      copier_src: templates/system
      sniff: ["applications/*/applicationset.yaml"]
    formerly: {ids: [gitops-app], copier_src: [templates/gitops-app]}
```

- `shapes.canonical(sid: str) -> str` returns the current id for a former id, and every other value unchanged.
- `shapes.copier_srcs(entry) -> list[str]` returns `[copier_src, *formerly.copier_src]`.
- `shapes.py check` verifies that each `formerly.copier_src` has a case in `detect-shape.sh` that prints the current id, and that no former id is the id of another entry.
- `detect-shape.sh` prints `system` for `_src_path` ending in `templates/system` or `templates/gitops-app`, and for the sniff `applications/*/applicationset.yaml`.
- `cplat shape --repo X` gives `"shape": "system"`. For a system repo, `unsupported` is `/component:* commands do not apply to a system repo; use /system:spec, /component:add or /instance:promote`.

### `systemrepo` (t2)

```python
@dataclass(frozen=True)
class SystemRepo:
    slug: str                      # owner/repo
    system: str                    # the one applications/<system>/
    components: dict[str, str]     # component name -> repo slug ("" when the entry names none)

def gh(args: list[str]) -> str                       # seam tests replace; raises PlatformError
def read(slug: str) -> SystemRepo                    # PlatformError(reason) when unreadable, not a system repo, or several systems
def check(slug: str) -> SystemRepo                   # read() + the caller can push (permissions.push/maintain/admin)
def lists(repo: SystemRepo, component_slug: str) -> bool   # by repo slug (case-insensitive), else by name == repo name
@contextmanager
def clone(slug: str) -> Iterator[Path]               # gh repo clone into a temp dir, removed afterwards
```

Reasons, used verbatim after `<slug>: `:

- `not found or not readable with this gh login`
- `is not a system repo (no applications/<system>/system.yaml)`
- `holds several systems (<a>, <b>)`
- `you cannot open a pull request in it (no write access)`

### One system per repo (AC-248.5)

The constant `gitops.SEVERAL_SYSTEMS` (and its copy in `render.py`):

```
this repo holds <n> systems (<a>, <b>): from 6.0 a repo holds one system; split it as the cluster guide describes: https://github.com/ika100/sdlc-foundry/blob/main/docs/CLUSTERS.md#splitting-a-repo-with-several-systems
```

- A `cplat` command prints `ERROR: <that line>` with no `fix:` line, exits 1 and has changed nothing (the check runs before any edit).
- `render.py` (every recipe that runs it) prints `ERROR: <that line>` on stderr and exits 1 before writing.
- The systems are sorted by name.

### Nothing to deploy (AC-248.3)

- `render.py`, for a system whose components are all libraries: stdout gets `nothing to deploy: <system> has only libraries; no cluster, instance or pin is needed` once per run, and the run exits 0 (`--check` too). `validate`, `quality`, `ci` and `test-fast` end green on a freshly created system repo of only libraries. That repo is the test fixture: `cplat system new` with one library, `--no-github`.
- `cplat platform doctor` in that repo: no `kube:<env>` rows, and one row `{"status": "ok", "name": "deploy", "detail": "nothing to deploy: <system> has only libraries"}`. `secret_needs` needs neither `SERVICE_REPOS_READ_TOKEN` nor `ALERTS_TOKEN`, so no secret row warns.
- `cplat system status`: prints `nothing to deploy: <system> has only libraries` and the component list, no instance table, exit 0. With `--json` the result is `{"system": "<s>", "deploys": false, "components": [...], "instances": []}`.
- `cplat tokens check` in that repo prints `nothing to deploy: <system> needs no deploy token` once, before its other lines. Its exit code stays as it is.

### Library with `.platform-app.yml` (AC-248.4)

`ship.deploy_targets(repo: Path) -> list[str]`, as Decision 5 describes. With `[]` the library behaves exactly like a 5.x library without the file:

- `ship start`: no `GITOPS_TOKEN` refusal.
- `ship deploy`: `not deployable (library): nothing to deploy`.
- `comprelease`: tags `main`'s head and gives the same reason text as a library today.
- `secret_needs.is_needed("GITOPS_TOKEN")`: `False`.
- `tokens.SECRETS["GITOPS_TOKEN"].target`: `None`, with the reason `the repo is a library: nothing to deploy`.
- `nextbuild`: deploy document `False`.
- spec chain deploy link: `n/a` with the reason `not deployable (library)`.

### `/component:new` (AC-248.1)

`cplat component new <name> <description> --type T --lang L --system <owner>/<repo> [--org O] [--no-github] [--dry-run]`

| Case | Exit | Effect | Output (stderr `ERROR:` line, or report) |
|---|---|---|---|
| no `--system` | 1 | nothing | `ERROR: a component belongs to a system: pass --system <owner>/<repo> for an existing system, or create one with /system:new <manifest>` |
| `--system` without `/` | 1 | nothing | `ERROR: --system takes the system repo <owner>/<repo>, not a system name` |
| system repo check fails | 1 | nothing | `ERROR: system repo <owner>/<repo>: <reason>` |
| created, PR fails | 1 | repo kept, link written | report as usual, then `ERROR: <owner>/<name> is created and kept, but listing it in <owner>/<repo> failed: <cause>` and `  fix: /component:add <name> --system <owner>/<repo>` |
| success | 0 | repo + link + PR | report `did` line `listed <name> in <owner>/<repo>: <PR URL>` |
| `--no-github` | 0 | local repo + link | next step `after the repo is on GitHub: /component:add <name> --system <owner>/<repo>` |

- `.platform-app.yml` is written for every type, with the same text as today: `gitops_apps:\n  - <owner>/<repo>\n`.
- The default `--org` is the owner of `--system`.
- `--type`/`--lang` defaults, invalid pairs and the 4.x flags (`--web`, `--gitops`, `--library`, `--type <shape>`, `--app`) behave as today. `--type gitops-app` and `--type system` fail as `unknown shape '<x>'`, listing the valid shapes.
- `--dry-run` with gh runs the check, a read-only call, and prints `check system repo <owner>/<repo> (one system, you can open a PR)` as its first `will_do` line.
- `--in-system-new` is hidden: no check, no PR.

`compose.add_remote(system_slug: str, components: list[str]) -> str` returns the PR URL and raises `PlatformError` with the cause.

### `/component:add --system` (AC-248.7, A9)

`cplat component add <name...> --system <owner>/<repo> [...]`

- Opens the PR in that repo from any directory and prints `opened <PR URL>`.
- `--pr` is implied. With `--system`, `--repo-dir` is used only when its origin is that slug.
- A library component gets `components.<name>: {type: library, lang: <lang>, repo: <owner>/<name>}` and needs no topic.
- A value without `/` fails with the one-line error of the table above.

### `/system:new` (AC-248.2)

- One PR in `<owner>/<system>-gitops` lists every component of the manifest, libraries included (`compose add <all names> --pr`).
- Each component repo gets `.platform-app.yml`.
- With no deployable component, the report's `did` gains `nothing to deploy: registered on no cluster`, and there is no `cluster-up` step and no `GITOPS_TOKEN` step.

### Unlisted components (AC-248.7)

- **Doctor** (component shapes only): a row named `system listing`.
  - Linked and listed: OK, `listed in <owner>/<repo>`.
  - Linked and not listed: WARN, `<name> is not listed in <owner>/<repo>`, fix `/component:add <name> --system <owner>/<repo>`.
  - No link file: WARN, `<name> belongs to no system (no .platform-app.yml)`, fix `/component:add <name> --system <owner>/<system repo>`.
  - Unreadable: OK, `not checked: <owner>/<repo>: <reason>`.
- **Fleet** (owner mode, `--dry-run` too): after the table, one line per unlisted component, `unlisted: <owner>/<name>: no system repo of <owner> lists it; fix: /component:add <name> --system <owner>/<repo or "<system repo>">`. An unreadable system repo gives `unlisted: not checked for <owner> (<slug>: <reason>)` instead of that owner's lines. `--json` gains `"unlisted": [{"repo": str, "system_repo": str | null, "fix": str}]`. `exit` does not change.
- A component repo is a platform-stamped repo whose canonical shape is neither `system`, `cluster-gitops` nor `platform`. It counts as listed when a `components.*.repo` of any `applications/*/system.yaml` of the owner's system repos names it.

### Split steps (AC-248.6)

`splitsteps.refusal(repo: Path) -> PlatformError | None`. `update.resolve` raises it first for a system repo with more than one system. The message is the first line below, the hint is empty, and the steps follow in the message after a newline:

```
this repo holds <n> systems (<a>, <b>): a repo holds one system from 6.0; nothing was changed. Split it first:
<b> moves to <owner>/<b>-gitops (<keeper> stays here):
  1. create <owner>/<b>-gitops and copy applications/<b>/ into it
  2. run devbox run render in <owner>/<b>-gitops and compare its applications/<b>/ with applications/<b>/ here
  3. in the cluster repo: /cluster:remove <b>, then /cluster:add <owner>/<b>-gitops (the application names stay the same)
  4. /component:add <c1> --system <owner>/<b>-gitops   (one line per component of <b>)
  5. only after the cluster's system-<b> application is synced from <owner>/<b>-gitops, remove applications/<b>/ here; removing it earlier lets Argo CD prune the workloads of <b>
```

- One block per system that moves, in name order.
- `<keeper>` is the system whose name the repo carries (`<keeper>-gitops`), else the first by name.
- `<owner>` comes from origin, else `github_org` of the answers.

### Template path line (AC-248.8)

`/platform:update` of a repo whose `_src_path` ended in `templates/gitops-app` adds the `did` line `template path: templates/gitops-app → templates/system (the shape is called system from 6.0)` to the same commit as today's rewrite of `_src_path`.

## Data

- No new file in generated repos.
- `.platform-app.yml` keeps its name and format, and is now written for libraries too.
- `.platform-version` and `.copier-answers.yml` are rewritten to `system` / `templates/system` by the next `/platform:update`.
