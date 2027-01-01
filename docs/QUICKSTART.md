# Quickstart: from an empty folder to a shipped feature

For new users: in about **15 minutes** you get a Python [API](GLOSSARY.md#api) running in a local Kubernetes [cluster](GLOSSARY.md#cluster), and about **25 minutes** later a feature you described in one sentence runs there. Most of that time is CI; your part is a few commands and answers.

You type slash commands in Claude Code, or just say what you want ("create a [system](GLOSSARY.md#system) with one Python API") and Claude runs the matching command. Every step below shows the command.

## Before you start

| You need | Check |
|---|---|
| [Claude Code](https://claude.com/claude-code), 2.1.311 or later | `claude --version` |
| A GitHub account and [`gh`](https://cli.github.com), logged in | `gh auth status` |
| [`uv`](https://docs.astral.sh/uv/) | `uv --version` |
| [`devbox`](https://www.jetify.com/devbox) | `devbox version` (install: `curl -fsSL https://get.jetify.com/devbox/install.sh \| bash`) |
| Docker, running | `docker info` |

> [!NOTE]
> You do not install `kubectl`, `k3d`, Argo CD or any language toolchain: each generated repository brings its own through `devbox`.

To install `devbox` and Docker:

<!-- tabs -->
<!-- tab: macOS -->
<!-- sample: manual: installs software on your machine -->
```bash
curl -fsSL https://get.jetify.com/devbox/install.sh | bash
brew install --cask docker
```

Start Docker Desktop once, then check with `docker info`.
<!-- tab: Linux -->
<!-- sample: manual: installs software on your machine -->
```bash
curl -fsSL https://get.jetify.com/devbox/install.sh | bash
curl -fsSL https://get.docker.com | sh
```

Start the Docker service (`sudo systemctl enable --now docker`), then check with `docker info`.
<!-- /tabs -->

## 1. Install the plugins (2 minutes)

Start Claude Code in an empty folder and run:

```text
/plugin marketplace add ika100/sdlc-foundry
/plugin install starter@sdlc-foundry
```

`starter` installs the four plugins you need to begin: <!-- generated: starter -->`shared`, `system`, `component` and `platform`<!-- /generated: starter -->. You can also install a plugin on its own; `component`, for example, brings `shared` with it. This needs Claude Code 2.1.311 or later (`claude update`).

Install for the user (the default scope), not with `--scope project`. A project install counts only for the folder it was made in. The repositories the platform creates would report the plugins as not installed.

> **GitHub Free:** private repositories work, and the automated merges wait for green CI. Without a paid GitHub plan, `main` cannot be protected against a direct push; see [Safety on the free plan](unattended-delivery.md#safety-on-the-free-plan).

**Restart Claude Code** (a running session keeps the old commands), then check your machine:

```text
/platform:doctor
```

**You will see** one row per check (tools, `gh` scopes, Docker, plugin versions), each `ok` or with the exact command that fixes it.

> [!TIP]
> **If a row fails:** run the fix it prints and run `/platform:doctor` again. A missing `gh` scope is fixed with `gh auth refresh -s repo,workflow,read:packages`.

The `starter` plugin is the starter set. Repositories created by the platform enable every other plugin they need (`instance`, `resource`, `api`, the language agents) in their own `.claude/settings.json`.

## 2. Create the system (3 minutes)

Save this as `taskboard.yaml`, with your GitHub user or organisation as `owner`:

<!-- sample: illustration file=taskboard.yaml -->
```yaml
system: taskboard
owner: <your-github-user>
components:
  - {name: taskboard-api, description: Task API, type: service, lang: python}
```

Then run:

```text
/system:new taskboard.yaml
```

**You will see** a plan first (a dry run): which repositories it creates and which steps reach GitHub, marked `[outward]`. Your command is the confirmation. It then creates three private repositories: `taskboard-gitops` (what runs where), `taskboard-api` (the service) and `<your-github-user>-cluster` (installs the operators, lists the system). It opens a pull request in `taskboard-gitops` that adds the API. Last come the next steps, among them one manual step: a fine-grained `GITOPS_TOKEN` secret for the service repository, so that dev follows `main`.

> [!TIP]
> **If it stops:** a name that is taken or invalid is refused before anything is created; change it in `taskboard.yaml`. If it stops halfway (a dropped network), run `/system:new taskboard.yaml --resume`.

## 3. Run it in a local cluster (7 minutes)

> [!WARNING]
> The first `cluster-up` starts a k3d cluster in Docker and reads your GitHub login. Make sure Docker is running.

Open Claude Code in the folder `taskboard-gitops` that step 2 created.

<!-- steps -->
1. Merge the pull request in `taskboard-gitops` from step 2 once its CI is green.
2. Start the cluster from the cluster repo, the folder `<your-github-user>-cluster` next to this one:

   <!-- sample: manual: starts a k3d cluster in Docker and reads your GitHub login -->
   ```bash
   cd ../<your-github-user>-cluster && devbox run cluster-up
   ```

   It creates a k3d cluster with Argo CD and the Gateway API, and prints its URLs. The first run takes about two minutes. It needs no merged pull request, so you can start it right away in a second terminal (Claude runs it in the background) and merge meanwhile.
3. Make the API reachable from your browser:

   ```text
   /component:set taskboard-api --expose
   ```

   This opens one pull request with the route and merges it itself once CI is green (tell it not to merge and it leaves the pull request open for you).
<!-- /steps -->

**You will see** the API answer within a minute or two of the merge:

<!-- sample: manual: needs the repositories and the merged pull requests from steps 2 and 3 on GitHub -->
```bash
curl http://taskboard-api.taskboard-dev.localhost:8088/health
```

> [!TIP]
> **If it does not answer:** run `/system:status` for one table of what runs where and whether Argo CD is synced. Port 8088 taken? `cluster-up` picks the next free port and prints it. More in [Run it on your laptop](https://ika100.github.io/sdlc-foundry/get-started/local-cluster/).

## 4. Describe a feature (5 minutes)

Open Claude Code in the `taskboard-api` folder:

```text
/component:spec "create and list tasks, each with a title and an optional due date, kept in memory"
```

**You will see** a [spec](GLOSSARY.md#spec) with numbered acceptance criteria, the assumptions it made for you, and at most a few questions. Answer them, read the criteria ([what to look for](REVIEWING-A-SPEC.md)), then approve:

```text
/component:spec approve 001
```

> [!TIP]
> **If the spec is not what you meant:** say what to change ("titles up to 200 characters"); it amends the spec before you approve.

## 5. Ship it (about 20 minutes)

```text
/component:ship 001
```

**You will see** it work on its own:

- a design and a plan;
- failing acceptance tests written from your criteria;
- code until they pass, then quality and security checks;
- a pull request, merged on green CI;
- the wait until dev runs the new image.

It stops only when it needs a decision from you.

When it reports done:

<!-- sample: manual: needs the feature shipped in step 5 -->
```bash
curl http://taskboard-api.taskboard-dev.localhost:8088/tasks
```

> [!TIP]
> **If it stops and asks:** answer, and it continues. If the session ends, run `/component:ship 001` again; it resumes where it stopped.

## What just happened

![Overview: one manifest to /system:new creates taskboard-gitops and taskboard-api, one sentence to /component:spec and /component:ship merges a tested PR on green CI, CI publishes the image to GHCR and Argo CD syncs the local cluster](img/quickstart-overview.svg)

- **One file says what runs where.** `system.yaml` in the GitOps repository lists the [components](GLOSSARY.md#component), their [resources](GLOSSARY.md#resource) and [environments](GLOSSARY.md#environment); every Kubernetes manifest is rendered from it.
- **Specs drive the code.** Your sentence became acceptance criteria, the criteria became tests, and the build was done when they passed.
- **Pull requests are the only way in.** Every change, including the deployment, was a pull request with green checks that Argo CD then applied.

## Next steps

- Add a database: `/resource:add postgres --type database`, then `/component:set taskboard-api --uses postgres`. See the scenario on [resources, secrets and observability](https://ika100.github.io/sdlc-foundry/scenarios/addons-secrets-observability/).
- Add a web UI and ship one spec across both repos: [User journey](USER-JOURNEY.md), chapters 2 to 4.
- Promote to staging and prod: [Promote safely](https://ika100.github.io/sdlc-foundry/scenarios/promote-safely/).
- Lost track? `/platform:next` shows where you are in the process and what waits for you, as choices.
- See what waits for you with `/platform:next` (`cplat next`), and choose how you are told in the [notifications guide](notifications.md).
- See a recorded local run, from a manifest to two running components: [Watch a real run](https://ika100.github.io/sdlc-foundry/get-started/watch-a-run/).

## Clean up

<!-- sample: manual: removes the cluster and deletes your GitHub repositories -->
```bash
devbox run cluster-down              # in <owner>-cluster: removes the cluster and its registry
gh repo delete <owner>/taskboard-api --yes
gh repo delete <owner>/taskboard-gitops --yes
gh repo delete <owner>/<owner>-cluster --yes
```

Something broken? Run `/issue:report`: it drafts an issue with diagnostics, secrets removed, and files it only after your OK.
