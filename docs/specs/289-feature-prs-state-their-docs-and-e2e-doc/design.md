# Design — 289 Feature PRs state their docs and e2e doc samples run

## Decisions

- **The docs rule is a pure function in `scripts/cplat/pr_rules.py`**, next to `title_error` and `spec_error`. CI, `cplat platform pr-check`, `scripts/check-pr-local.py`, `cplat pr open` and `cplat component ship pr` all call it, so they give one verdict and one message (AC-289.4). It stays standard library only. Reason: CI loads `pr_rules.py` by path, with nothing else installed.
- **The reader-page list moves into a new standard-library module `scripts/cplat/readerpages.py`.** `scripts/docsamples.py` re-exports it. The list never needed YAML: it is regexes over `site/scripts/sync-docs.mjs` plus a glob of the site pages. Only `docsamples.py`'s top-level `import yaml` kept the list out of CI's reach. This follows the note "The rule belongs beside the title and spec rules…".
- **The docs rule applies where the reader-page list is defined.** If `site/scripts/sync-docs.mjs` does not exist, `pr_rules.reader_paths()` returns `None` and the library functions report nothing. The CI script refuses that case with an error, because CI always runs in the platform repo. So the real gate can never pass silently (ADR-074). Without the file there is no defined set of reader pages to name, and the platform-shaped mini repos in older tests (`tests/cplat/test_150_pr_check.py`, `test_ship_pr_126.py`, …) stay out of scope without changes.
- **CI runs the rule in its own job, `docs-required`.** The job has no meta-event `if:`, so a description edit re-runs it without a new commit. It joins `ci-success.needs` and `OWN_JOBS`, which follows the note "The CI run after a description edit repeats only the jobs…". The rule gets its own job, not a step in `spec-required`, so its red result is named in the checks list.
- **`cplat pr open` checks the docs rule before anything changes.** The check sits next to the spec rule: exit 2, `Refused`, nothing committed. **`cplat component ship pr` checks it right after the spec rule**: before `devbox run ci`, before any push, exit 2 (`DocsRefused`, like `BodyRefused`). Neither one escalates or asks (AC-289.5).
- **`--docs-none "<reason>"` appends the docs line to the body once.** If the body already holds a valid docs line, nothing is added. An empty or placeholder reason is refused, because `cplat` never invents a reason (A5).
- **No label skips the rule** (A4). `--label no-spec` has no effect on it.
- **The sample runner fails an `e2e` run that ran 0 blocks.** The message uses the ADR-074 format. The count line is still printed and stays the last line. A `fast` run with 0 blocks still passes (AC-289.7).
- **Two static guards in `check-docs.py`** protect the samples between nightly e2e runs. First, every `e2e` shell or console block must show output with at least one line other than `...` (AC-289.6). Second, the whole-site rule `e2e-samples` fails when no reader page has a shell or console block marked `e2e` (AC-289.8). YAML blocks do not count, because the runner skips them in `e2e` mode (note "The sample runner skips YAML blocks…").
- **Samples: three read-only system-repo commands on three guides.** `cplat system autonomy show` goes in `docs/autonomy.md`, `cplat system status` in `docs/HOW-IT-WORKS.md` and `cplat model show` in `docs/RESOURCES.md`. Each sits under the slash command the page already describes (A8). They read `system.yaml` in the e2e's gitops checkout and need no clean tree, so the uncommitted staging promotion does not disturb them (note "Candidates for samples…"). The coder may swap a command that turns out to need a kube context for another read-only one, as long as there are still ≥3 blocks on ≥2 pages.
- **ADR-074 gets a coverage amendment** with the doc sample step (note "A gate that checked nothing fails is ADR-074…"). There is no new ADR: the docs line is a house rule of this repo, documented in CONTRIBUTING.md like the spec rule. The ADR-worthy part, "an empty gate fails", already exists.
- **`/component:ship` learns the option in one clause of its Phase `pr` step.** The edit keeps the prompt's byte count at or below its current size (rule 6 of `docs/rules/README.md`). Without the clause, an unattended ship would treat a `docs:` refusal as output the prompt does not describe and start a diagnose agent. `build-pr.md` needs no change: its "Exit 2: fix the reason it prints, then call it again" already covers `cplat pr open`.
- PR template and CONTRIBUTING.md show the docs line (note "The PR description template and the contributing guide…"). In the template the line sits inside an HTML comment, so an untouched template never counts as a decision (AC-289.2).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/readerpages.py` | reader-page list from `site/scripts/sync-docs.mjs` + site pages; stdlib only | new |
| `scripts/cplat/pr_rules.py` | docs line parsing, scope, `docs_error`, `added_files`, `reader_paths` | changed |
| `scripts/check-docs-required.py` | CI entry of the docs rule (env in, `ERROR:`/`OK:` out) | new |
| `.github/workflows/ci.yml` | job `docs-required`; `ci-success.needs`; `OWN_JOBS` | changed |
| `scripts/check-pr-local.py` | docs rule in `devbox run ci` (ci-local) | changed |
| `scripts/cplat/house_rules.py` | rule `docs` in `cplat platform pr-check` | changed |
| `scripts/cplat/pr_open.py`, `scripts/cplat/pr.py` | docs check before commit; `--docs-none` | changed |
| `scripts/cplat/ship.py` | docs check in `component ship pr`; `--docs-none` | changed |
| `scripts/docsamples.py` | re-export of `readerpages`; output guard for `e2e` blocks; `e2e_coverage` | changed |
| `scripts/check-docs.py` | whole-site rule `e2e-samples` | changed |
| `scripts/docsamples_run.py` | `e2e` mode fails on 0 blocks | changed |
| `tests/e2e/run.sh` | the doc step's `fail` names the checked-nothing line | changed |
| `plugins/component/commands/ship.md` (+ register, versions) | `--docs-none` on a `docs:` refusal | changed |

## Contract

### Terms (exact)

- **Platform code**: a changed path that starts with `scripts/`, `plugins/` or `templates/` (`pr_rules.CODE`, unchanged).
- **Changed files**: `git diff --name-only <base>...<head>`. **Added files**: the same with `--diff-filter=A`. `cplat pr open` adds the uncommitted paths of `git status --porcelain --untracked-files=all`, and counts status `A` or `??` as added.
- **Reader page**: a POSIX path relative to the repo root that is in `readerpages.reader_pages(root)` at the checked-out tree. That is `README.md`, the `docs/*.md` sources listed in `site/scripts/sync-docs.mjs` minus `EXCLUDED`/`EXCLUDED_DIRS`, and the hand-written `site/src/content/docs/**/*.md(x)` minus `SITE_GENERATED` and the synced copies. A deleted page does not count. Changelog fragments, specs, ADRs, generated reference pages and the excluded maintainer pages never count (A3).
- **In scope**: the title matches `pr_rules._SPLIT`, its type is not `revert`, the changed files hold platform code, and one of these is true: the type is `feat`; the title has `!`; an added file matches `docs/changelog.d/*.breaking.md`. Scope `"feat"` wins over `"breaking"` for the message. A title `_SPLIT` does not match is not in scope; `pr-title` reports it.
- **Docs line**: after HTML comments are removed from the body (every `<!-- … -->`, then an unclosed `<!--` to the end), a line matching
  `^[ \t]*docs:[ \t]*none,[ \t]*(?P<reason>.*?)[ \t]*$` (case-insensitive, multiline). It is **valid** when `reason` is non-empty and `reason != "<reason>"`. One valid line is enough.

### `scripts/cplat/readerpages.py` (stdlib only)

```python
SYNC = "site/scripts/sync-docs.mjs"
SITE = "site/src/content/docs"
SITE_GENERATED: tuple[str, ...]   # moved from docsamples, same value
EXCLUDED: set[str]                # moved from docsamples, same value
EXCLUDED_DIRS: tuple[str, ...]    # moved from docsamples, same value
def reader_pages(root: Path) -> list[Path]   # same result as docsamples.reader_pages today
```

`docsamples.py` keeps the names `reader_pages`, `SITE_GENERATED`, `EXCLUDED`, `EXCLUDED_DIRS` as re-exports, so existing importers do not change.

### `scripts/cplat/pr_rules.py` additions (stdlib only, also when loaded by path)

```python
DOCS_PLACEHOLDER = "<reason>"
BREAKING_FRAGMENT = re.compile(r"^docs/changelog\.d/[^/]+\.breaking\.md$")

def docs_reason(body: str) -> str | None
    # the reason of the first valid docs line, else None
def with_docs_line(body: str, reason: str) -> str
    # body unchanged if it already has a valid docs line; else body.rstrip("\n") + "\n\nDocs: none, <reason>\n"
    # (reason whitespace collapsed to single spaces). ValueError("--docs-none needs a reason") when the
    # collapsed reason is empty or equals "<reason>".
def docs_scope(title: str, files: list[str], added: list[str]) -> str | None
    # "feat" | "breaking" | None
def reader_paths(repo) -> set[str] | None
    # None when <repo>/site/scripts/sync-docs.mjs is missing; else the reader pages as POSIX paths relative to repo
def added_files(repo, base: str, head: str = "HEAD") -> list[str]
def docs_error(title: str, body: str, files: list[str], added: list[str], readers: set[str] | None) -> str | None
```

`docs_error` returns `None` when `readers is None`, when the PR is not in scope, when some file of `files` is in `readers`, or when `docs_reason(body)` is not `None`. Otherwise it returns exactly one line:

```
docs: this <feat|breaking> PR changes <n> platform file(s) (<first 3 code paths, ", "-joined>[ …]) but no reader page: change a reader page (README.md, a guide under docs/ or a site page) that describes it, or add the line `Docs: none, <reason>` to the PR description
```

The message starts with `docs:` itself. Every caller prints it as `ERROR: <message>`, which gives `ERROR: docs: …` everywhere (AC-289.1, AC-289.4).

### CI: `scripts/check-docs-required.py` and job `docs-required`

- Env: `PR_TITLE`, `PR_BODY`, `BASE_SHA`, `HEAD_SHA`. It loads `pr_rules.py` by path, the same way `check-spec-required.py` does.
- If `site/scripts/sync-docs.mjs` is missing, it prints `ERROR: docs: the reader-page list site/scripts/sync-docs.mjs is missing, so the docs rule cannot run` and exits 1.
- If `docs_error` returns a message, it prints `ERROR: <message>` and exits 1.
- Otherwise it prints `OK: docs rule satisfied` and exits 0.
- Job: `name: docs-required (feature PRs state their docs)`, `if: github.event_name == 'pull_request'`, checkout with `fetch-depth: 0` (the pinned SHA the other jobs use), `permissions: contents: read`, `run: python3 scripts/check-docs-required.py`. It is added to `ci-success.needs`, and `OWN_JOBS` becomes `spec-required,pr-title,docs-required,ci-success`. The `pull_request` types already include `edited`, so a corrected description gets a new verdict without a commit.

### `cplat platform pr-check`

- `RULES` gains `"docs"` after `"spec-required"`. `check()` appends `pr_rules.docs_error(title, body, changed(repo, base), added(repo, base), pr_rules.reader_paths(repo))` as is, with no extra prefix. The text output is `ERROR: docs: …` and exit 1; `--json` puts the same string in `problems`. `--label` never changes the result.
- The OK line names `docs` among the rules. `PR_OPEN_RULES` stays without `docs`, because `pr open` checks it earlier.

### `scripts/check-pr-local.py` (ci-local)

After the spec rule it prints either `ERROR: <message>` or `docs: OK: docs rule satisfied`, with the same inputs as the spec rule plus `pr_rules.added_files(".", base)` and `pr_rules.reader_paths(".")`. With no PR it prints `docs: skipped (no pull request yet)`.

### `cplat pr open --docs-none REASON`

- New option `--docs-none REASON` (`Opts.docs_none: str | None = None`).
- Platform repo (`settings.declared_shape == "platform"`), in this order, before `_closes`:
  1. If `--docs-none` is given, write `pr_rules.with_docs_line(body, reason)` to the staged body file. A `ValueError` becomes `Refused("--docs-none needs a reason", hint='write why no reader page changes: --docs-none "<reason>"')`.
  2. After the spec rule, compute `docs_error(title, resolved_body, branch_files + uncommitted, added + uncommitted_added, reader_paths(repo))`. If it returns a message, `Refused(<message>, hint='change the reader page that describes it, or run again with --docs-none "<why no reader page changes>"')`.
- A refusal exits 2 with `ERROR: docs: …` and `  fix: …` on stderr. Nothing is committed, pushed, escalated or asked.
- Not the platform repo: `--docs-none` adds the note `note: --docs-none ignored, only the platform repo has the docs rule`. The body is unchanged.
- After a re-run with the option, the PR body holds the line `Docs: none, <reason>` exactly once (AC-289.5).

### `cplat component ship pr --docs-none REASON`

- New option on the `pr` subparser. `open_pr(repo, title, body_file, no_spec=False, docs_none=None)`.
- Platform repo: `original_body` is taken right after `_fill_closes`. Then `--docs-none` writes `with_docs_line` to `body_file`; a `ValueError` becomes `DocsRefused("--docs-none needs a reason", hint=…)`. After the spec rule comes `docs_error(title, body, changed_files(repo, base), added_files(repo, base), reader_paths(repo))`. If it returns a message, it raises `DocsRefused(message, hint='change the reader page that describes it, or run again with --docs-none "<why no reader page changes>"')`.
- `class DocsRefused(PlatformError): exit_code = 2`. It is raised before `run_ci` and before `git push`, so no `escalate()` runs and the state's phase does not change.
- Because the docs line counts as a body change, an already open PR gets the new body through `gh pr edit --body-file`.

### Doc samples

- `scripts/docsamples.py`
  - `check_samples` adds: for a block with `marker == "e2e"` and `lang in SHELL_LANGS`, the expected output is the `$`-less lines of a `console`/`shell-session` block, or else the text of the directly following `output` block. If there is none, or every non-blank line is `...`, the problem is
    `<rel>:<line>: e2e block shows no output to compare: follow it with an output block (or console output lines) that has a line other than ...`
  - `def e2e_coverage(pages: list[Path]) -> list[str]`: `[]` when some page has a block with `marker == "e2e"` and `lang in SHELL_LANGS`. Otherwise it returns exactly
    `["e2e samples: no shell or console block on a reader page is marked e2e, so the cluster e2e would have nothing to run; mark a read-only sample e2e and show its output"]`
- `scripts/check-docs.py`: among the whole-site rules (no page arguments), `found += [("e2e-samples", p) for p in docsamples.e2e_coverage(sorted(READERS))]`. It is not advisory.
- `scripts/docsamples_run.py --mode e2e`: when 0 blocks ran, it prints
  ``doc samples: checked nothing: no `e2e` sample ran - mark at least one shell or console block of a reader page e2e``
  then the unchanged last line `doc blocks: 0 run, 0 failed`, and exits 1. `--mode fast` with 0 blocks prints `doc blocks: 0 run, 0 failed` and exits 0, as today.
- `tests/e2e/run.sh`: on `doc_rc != 0` it fails with the `checked nothing` line when the log has one, else with `doc block <first FAIL line>` as today. The literal `fail "doc block ` stays.
- Pages: each new block is preceded by `<!-- sample: e2e -->` and shows its output (a `console` block with `$ ` lines, or a bash block plus an `<!-- sample: output -->` block). Variable lines are written as `...`, and at least one stable line is kept. If the page's example output names a system other than the e2e's, the page carries `<!-- sample-system: <name> -->` so that the runner substitutes `e2e`.

### `plugins/component/commands/ship.md`

Phase `pr`, step 2: the parenthesis `(platform repo: \`--no-spec\`)` also names `--docs-none '<why no reader page changes>'` for a `docs:` refusal. The file does not grow in bytes. If `cplat platform rules check` classes the clause as a rule, it gets an entry in `docs/rules/plugins/component/commands/ship.yml`. The `component` plugin gets a minor version bump in `plugin.json` and `marketplace.json`.

## Data

None.
