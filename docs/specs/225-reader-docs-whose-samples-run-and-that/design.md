# Design — 225 Reader docs whose samples run and that read well

## Decisions

- **One checker, split into modules.** `scripts/check-docs.py` stays the one docs checker (CI, `devbox run quality`, `ci-local`). The new rules live in small modules next to it that it imports: `scripts/docsamples.py` (pages, blocks, markers), `scripts/docrefs.py` (cplat, shapes, agents, generated lists), `scripts/docprose.py` (readability, terms, glossary links), `scripts/docmedia.py` (images and recordings). Running samples is not checking, so it is a separate runner, `scripts/docsamples_run.py`, used by the fast suite and the cluster e2e. ADR: `doc-sample-markers` (to be created with `cplat adr add`).
- **A rule goes live in two steps.** Each new rule id starts in `ADVISORY` (printed as `WARN`, not counted). The page tasks check their pages with `--strict`; the last task of each PR removes the PR's rule ids from `ADVISORY`. Otherwise the first tool task would turn the existing AC-161.1 test (`check-docs.py` passes on the real pages) red before any page is marked, and the tool task's checks could not pass alone.
- **Markers are comments on the line before the fence** (A7): `<!-- sample: … -->` in `.md`, `{/* sample: … */}` in `.mdx`, because MDX does not accept HTML comments.
- **Reader pages** are `README.md`, every `docs/*.md` that `site/scripts/sync-docs.mjs` publishes, and the hand-written pages under `site/src/content/docs/`. Excluded are `docs/AGENTS.md`, `docs/BASELINES.md`, `docs/PERFORMANCE.md`, `docs/CHANGELOG.md`, `docs/adr/**`, the specs, the backlog, plugin READMEs, the generated site folders and `docs/STYLE-GUIDE.md`. The style guide is excluded because it quotes the replaced terms it bans. `docs/GLOSSARY.md` is a reader page, exempt only from the first-use link rule (AC-225.8).
- **The verification record** is the folder `record/` in the spec folder: `record/README.md` (version, date, index), `record/blocks.md` (AC-225.4), `record/pages-<group>.md` (AC-225.5, one file per page group, so the page tasks do not share a file) and `record/media.md` (AC-225.12). It sits next to the verifier's own `verification.md`, which links to it.
- **The permanent media list is `docs/media.yml`.** `check-docs.py` reads it to fail an unlisted image after this spec is done. `record/media.md` is the table of it at the time of the run (AC-225.12).
- **Only screenshots and recordings must be in the media list** (`.png .jpg .jpeg .gif .webp .cast .cast.gz`). SVG diagrams are drawn, not recorded, so they need alt text only. Remote images (the README badges) need alt text and are not listed.
- **The console screenshots stay and are listed, and no new ones are made.** `docs/console.md` keeps its screenshots because AC-122.52 (`tests/cplat/test_122_guide.py`) needs them in the console's guide. They are listed in `docs/media.yml` with `/platform:ui`, version and date from their git history. If one of them shows a maintainer account, organisation or home path, the task stops and escalates, because the spec allows neither a new console screenshot nor removing it.
- **Diagrams are committed SVGs, inlined at build time** (A11). An SVG loaded through `<img>` cannot read the page's CSS variables. So `site/src/plugins/rehype-inline-diagrams.mjs` (a Sätteri hast plugin, the named export `satteriInlineDiagrams` = `{name, element: {filter: ['img'], visit}}`, wired as `markdown.processor: satteri({ hastPlugins: [...] })`, since Astro 7 with Sätteri has no `markdown.rehypePlugins`) replaces each `<img>` of `docs/img/diagrams/*.svg` with the SVG itself at build time: `role="img"`, `aria-label` set to the alt text, and a `<title>`. On GitHub the same file shows through `<img>` with the fallback colours of its `var(--…, #hex)`. No script runs at view time. ADR: `themed-diagrams-inlined-at-build` (to be created).
- **Starlight steps and tabs on a page synced from `docs/`.** `sync-docs.mjs` writes `docs/QUICKSTART.md` as `get-started.mdx` when it has `<!-- steps -->` or `<!-- tabs -->` regions, and turns those regions into `<Steps>` and `<Tabs>`/`<TabItem>`. GitHub alerts (`> [!NOTE]`, `[!TIP]`, `[!WARNING]`, `[!CAUTION]`) become Starlight asides on every synced page. The hand-written `get-started/local-cluster.md` becomes `local-cluster.mdx` and uses the components directly. AC-161.1's test names the file `local-cluster.md`, so that one path in `tests/cplat/test_161_docs.py` changes to `.mdx` in the same task. The slug does not change.
- **Readability bar** (A9, A10): 35 words per sentence, a mean of 20 per page, 100 words per paragraph, a lead of at most 2 sentences and 50 words, and the replaced-term list. ADR: `reader-page-readability-bar` (to be created).
- **The glossary term list holds only the domain-model nouns a reader would not take for an everyday word.** These are System, Component, API, Resource, Resource instance, Cluster, Environment, Instance, Spec and Shape, plus the platform terms the style guide adds. Run, Plan, Release, Issue and Owner are left out: whole-word matching would turn every verb "run" or "release" into a required glossary link. The domain-model page still defines them.
- **Departs from note "Extend `check-docs.py` and the fast test that already reads `docs/QUICKSTART.md` (spec 161) instead of adding a second checker".** `check-docs.py` is extended through modules, as the note says, with two exceptions. First, the check of the built site (`site/scripts/check-dist.mjs`, AC-225.10, AC-225.11) runs in Node after `npm run build`, because only the build output shows the requests the site makes. Second, the page samples run from a new `tests/cplat/test_doc_samples_pages.py`, because `test_161_docs.py` holds spec 161's criteria. The new test runs the quickstart's blocks too.
- Notes "fonts are bundled" and "AGENTS.md out of scope" are followed: no font host is added, and `docs/AGENTS.md` is excluded from every new rule.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/docsamples.py` | reader pages, fenced blocks, marker grammar, the `samples` rule, `list` CLI | new (pr1) |
| `scripts/docsamples_run.py` | runs `fast` and `e2e` blocks, output normalisation and comparison, CLI | new (pr1) |
| `scripts/docrefs.py` | cplat subcommands and flags, shapes, `<plugin>:<agent>`, generated regions | new (pr1) |
| `scripts/check-docs.py` | wires the rules, `ADVISORY`, `--strict`, `--write-generated` | changed (pr1–pr3) |
| `site/src/plugins/remark-sample-notes.mjs` | visible note for `manual` blocks | new (pr1) |
| `tests/e2e/run.sh` | runs the `e2e` doc blocks in the `core` part | changed (pr1) |
| `tests/cplat/test_doc_samples_pages.py` | the fast suite runs every `fast` block of the reader pages | new (pr1) |
| `scripts/docprose.py` | prose extraction, sentence and paragraph limits, lead, terms, glossary links | new (pr2) |
| `docs/STYLE-GUIDE.md`, `docs/GLOSSARY.md` | the rules and term list; the glossary (site: Reference) | new (pr2) |
| `site/scripts/check-dist.mjs`, `site/scripts/contrast.mjs` | build test: no third-party request, copy button and titles; contrast | new (pr3) |
| `scripts/docmedia.py`, `scripts/scrub-recording.py`, `docs/media.yml` | image alt text, media list, recording scrubbing | new (pr3) |
| `site/src/plugins/rehype-inline-diagrams.mjs` | inlines the theme-coloured diagrams | new (pr3) |
| `site/scripts/lib.mjs`, `site/scripts/sync-docs.mjs` | alerts to asides, steps and tabs regions, `.mdx` output | changed (pr3) |

## Contract

### Marker grammar (AC-225.1)

The marker is on the line directly before the opening fence, with the same indent as the fence. No blank line may come between them.

```
<!-- sample: fast [repo=<shape>] [file=<name>] [cwd=<dir>] -->
<!-- sample: e2e [cwd=gitops|<component>] -->
<!-- sample: output -->
<!-- sample: illustration [file=<name>] -->
<!-- sample: manual: <reason> -->
```

In `.mdx`: `{/* sample: fast */}` and so on, with the same grammar. A page-level line `<!-- sample-system: <name> -->` (or `{/* sample-system: <name> */}`) names the page's example system for e2e substitution. The default is the `system:` of the page's first manifest block.

Blocks that need a marker are fences whose language is `bash`, `sh`, `shell`, `zsh`, `console`, `shell-session`, `yaml` or `yml`. Any fence may carry `output`, `text` included.

`docsamples.py` API:

```python
@dataclass(frozen=True)
class Block:
    page: Path; line: int            # line of the opening fence (1-based)
    lang: str; text: str; indent: int
    marker: str | None               # fast | e2e | output | illustration | manual | None
    reason: str | None               # for manual
    attrs: dict[str, str]            # repo, file, cwd
def reader_pages(root: Path = ROOT) -> list[Path]
def blocks(page: Path) -> list[Block]            # every fenced block, in page order
def sample_system(page: Path) -> str | None
def check_samples(page: Path, rel: str) -> list[str]   # problem lines of the rule `samples`
```

CLI: `python scripts/docsamples.py list [--marker M] [--json] [PAGE...]`. The text form prints one line `<rel>:<line> <marker> <lang>` per block. The JSON form is a list of `{"page", "line", "marker", "reason", "lang", "attrs"}`.

Problem lines (rule `samples`; `<n>` is the line of the fence):

- `<rel>:<n>: <lang> block has no sample marker (fast, e2e, output, illustration or manual: <reason>)`
- `<rel>:<n>: sample marker manual needs a reason (manual: <reason>)`
- `<rel>:<n>: unknown sample marker '<word>'`
- `<rel>:<n>: illustration is not valid YAML: <error>`
- `<rel>:<n>: invalid system manifest: <error>` (an illustration or `fast` YAML block with `system` and `components`, as in AC-161.2)
- `<rel>:<n>: <lang> illustration has no <placeholder>: mark it fast, e2e or manual: <reason>`. A placeholder matches `<[A-Za-z][\w .:/|-]*>`.
- `<rel>:<n>: output block follows no block`. An `output` block must be the first fenced block after another block.

On the site, `remark-sample-notes.mjs` replaces a `manual` marker with `<p class="sample-manual">Not run automatically: <reason></p>`, placed directly before the code block. Other markers are removed from the output.

### Running blocks (AC-225.2, AC-225.3)

```python
@dataclass
class Result:
    block: Block; ok: bool; output: str; reason: str | None   # reason: why it failed
def run_block(block: Block, *, mode: Literal["fast", "e2e"], env: Env, files: dict[str, str]) -> Result
def run_page(page: Path, *, mode, env: Env) -> list[Result]   # page order; files from earlier file= blocks
def normalise(text: str, *, scratch: Path | None) -> str
def matches(produced: str, expected: str) -> bool             # after normalise; a line "..." matches zero or more lines
```

CLI: `python scripts/docsamples_run.py --mode fast|e2e [--work DIR] [--system NAME] [--port P] [PAGE...]`. It prints `==> doc block <rel>:<line>` before each block. A failure prints `FAIL <rel>:<line>: <reason>`. The last line is `doc blocks: <n> run, <f> failed`, and the exit code is 1 when a block failed.

- **shell** (`bash sh shell zsh`): the block's text runs as `bash -euo pipefail <file>` in the scratch directory, with a 60 s timeout in `fast` and 600 s in `e2e`. The output is stdout and stderr together.
- **console** / **shell-session**: lines starting `$ ` are commands, joined with the next line when they end in `\`. The other lines are the expected output of the command before them. The commands run in one shell, and the produced output is compared like an `output` block.
- **yaml** in `fast`: it must parse (and validate when it is a manifest). With `file=<name>` it is written to `<scratch>/<name>`, and to every later `fast` block's scratch on the page. An `illustration` YAML block with `file=` is written the same way.
- **`repo=<shape>`**: the scratch is a copy of a repository generated once per session with `copier copy templates/<shape> <cache> --defaults --trust --skip-tasks --data project_name=demo-<shape>`, then `git init` and one commit. An unknown shape fails with `unknown shape <x>`.
- **`fast` environment**: a fresh scratch directory per block. `HOME=<scratch>/home`. `HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY` are set to `http://127.0.0.1:9`, and `UV_OFFLINE=1`. `PATH` is led by shims: `cplat` runs `<sys.executable> <root>/scripts/cplat/cplat.py`, and `gh` exits 1 with `gh: no network in a fast sample`. Git gets a user name and email. No `CPLAT_*` variable is inherited.
- **`e2e` environment**: the cwd is `<work>/<system>-gitops` (`cwd=gitops`, the default) or `<work>/<component>`. Before the block runs, the page's example system name is replaced as a whole-word prefix by the e2e's system (`taskboard` becomes `e2e`, `taskboard-api` becomes `e2e-api`), and `localhost:8088` by `localhost:<port>`. The block runs with the e2e's exported cluster variables (`LOCAL_CLUSTER`, `WITH_ARGO=0`, `REGISTRY_PORT`) and its `devbox` shim, and `gh` is shimmed as in `fast`. Blocks run in page order, pages in `reader_pages()` order.
- **Output**: a block followed by an `output` block passes when `matches(produced, expected)`. Without one it passes on exit code 0. The failure reasons are `exit <code>: <last 5 lines>`, `output differs: <first differing line, expected vs produced>` and `timeout after <s> s`.
- **`normalise`** replaces RFC 3339 / ISO timestamps with `<time>`, `HH:MM[:SS]` with `<time>`, durations `\d+(\.\d+)? ?(ms|s|min)` with `<duration>`, UUIDs with `<id>`, hex runs of 7 to 64 characters with `<hash>`, the scratch path with `<tmp>` and `$HOME` with `~`. It also strips trailing whitespace and drops a trailing blank line.

`run.sh`: one step `==> Doc blocks of the reader pages (e2e markers)` as the last step of the `core` part (in `all`, after the core steps). It runs `python3 scripts/docsamples_run.py --mode e2e --work "$work" --system e2e --port "$port"`. A failure ends the e2e with `fail "doc block <rel>:<line>: <reason>"`, and the count line is printed (AC-225.3).

`tests/cplat/test_doc_samples_pages.py` has one parametrised test per page that has `fast` blocks, `test_fast_blocks_pass[<rel>]`. It fails with the `FAIL` lines. Its runtime is at most 60 s with `-n auto`.

### Code references and generated lists (AC-225.6, rule `code-refs`)

Scanned in code only: fenced shell blocks and inline code spans of reader pages.

- `cplat <a> [<b>]`. The forms `plugins/shared/bin/cplat` and `uv run scripts/cplat/cplat.py` count too. `<a>` must be in `cplat.NOUNS`, in `cplat.PLUMBING` or be `runs`, and a word in `cplat.MOVED` is refused. For a noun, `<b>` must be a verb of `NOUNS[<a>]`, unless it is a `<placeholder>` or missing before `--help`.
  - `<rel>:<n>: cplat <a> is not a cplat command`
  - `<rel>:<n>: cplat <a> is cplat <new> since 5.0`
  - `<rel>:<n>: cplat <a> has no verb <b> (verbs: <sorted, space-separated>)`
- **Flags** on the same command, up to `|`, `;`, `&&`, `||` or the end of the line. A flag is accepted when one of these holds:
  - it appears as a string literal `"--x"` or `'--x'` in the resolved module, or in the `scripts/cplat` modules it imports, up to depth 2;
  - it is on the cplat docstring's usage line of that subcommand;
  - it is `--help` or `-h`.

  The scan reads each module once per run. Otherwise: `<rel>:<n>: cplat <sub> has no <flag>`.
- **Shapes**, in these places: the value of `shape: <x>` in YAML blocks and code, the argument of `--type <x>` after `cplat adopt`, a `templates/<x>` path, and a whole code span matching `^(service|library|web|gitops|cluster)-[a-z0-9]+$` that is not a devbox recipe. `<x>` must be an id of `shapes.yml` (`templates/<x>`: a template directory). Otherwise: `<rel>:<n>: shape <x> is not in shapes.yml (shapes: <ids>)`.
- **Agents**: `(?<![\w/.:-])(<plugin>):([a-z][a-z0-9-]*)(?![\w:/-])`, where `<plugin>` is a directory of `plugins/`, must name `plugins/<plugin>/agents/<agent>.md`. Otherwise: `<rel>:<n>: <plugin>:<agent> names no agent (plugins/<plugin>/agents/<agent>.md)`.
- **Generated regions**: `<!-- generated: shapes -->` … `<!-- /generated: shapes -->` and `<!-- generated: starter -->` … `<!-- /generated: starter -->`, in MDX `{/* … */}`.
  - `starter` is inline and renders the starter set of `plugins/starter` as `` `shared`, `system`, `component` and `platform` `` (backticked names, commas, `and` before the last).
  - `shapes` renders a table `| Shape | What it is | Deployable | Status |`, one row per non-declared shape of `shapes.yml` in file order. "What it is" is the `default_stack` as `language / framework`, or `gitops` for the gitops shapes.
  - A region whose content differs: `<rel>:<n>: generated <name> list is out of date: run python scripts/check-docs.py --write-generated`. `--write-generated` rewrites every region of the reader pages and prints `wrote <rel>` for each changed file.

### Readability, terms and the glossary (AC-225.7, AC-225.8, rules `prose` and `glossary`)

**Prose** is every line of a reader page except these:
- front matter, fenced code and HTML or MDX comments;
- tables (lines starting with `|`) and headings;
- lines that start with `<` or `{` (HTML or JSX), MDX `import` and `export` lines, `:::` directive lines, link reference definitions and generated regions;
- lines that hold only an image.

In the prose, inline code counts as one word. Link text counts and the URL does not. Blockquote markers are stripped.

- **Paragraph**: consecutive prose lines between blank lines. Each list item, with its continuation lines, is its own paragraph.
- **Sentence**: text up to `.`, `!` or `?` followed by whitespace and then an uppercase letter, a digit or the end. `e.g.`, `i.e.`, `etc.`, `vs.`, decimals and versions do not end a sentence. A list item without end punctuation is one sentence.
- **Word**: a whitespace-separated token with a letter or digit in it.
- **Lead**: the first paragraph before the first `##` heading. On a `docs/` page or `README.md` it comes after the `#` title, on a site page after the front matter, and on a `template: splash` page it is the front matter's `hero.tagline`.

Problem lines (rule `prose`):

- `<rel>:1: no lead paragraph before the first heading`
- `<rel>:<n>: lead has <s> sentences and <w> words (at most 2 and 50)`
- `<rel>:<n>: sentence of <w> words (at most 35): "<first 8 words>…"`
- `<rel>:1: mean sentence length <m> words (at most 20)` (`<m>` with one decimal)
- `<rel>:<n>: paragraph of <w> words (at most 100)`
- `<rel>:<n>: '<term>' is replaced: use '<instead>'` (whole word, case-insensitive, prose only)

`docs/STYLE-GUIDE.md` holds the numbers above and a table under `## Terms`. `docprose.py` parses its rows:

```
| Replaced | Use instead |
|---|---|
| addon, add-on | resource |
| product spec | system spec |
```

A replaced term is always kept out of prose. It must not be a shape id, a command name or a file name, because those stay valid in code.

`docs/GLOSSARY.md` (site: `reference/glossary`, listed under Reference in the sidebar) has one `## <Term>` entry per term. The entry heading is followed by:

```
Also: <alias>, <alias>.            (optional)
Home: <repo path of the term's home page>   (optional)
<one or two plain sentences>
```

The anchor is the GitHub/Starlight slug of the heading (lowercase, spaces to `-`, punctuation dropped).

The rule `glossary` covers every glossary term (heading and aliases), longest first; a match inside a longer term's match is not a use of the shorter term. On each reader page except the glossary and the term's home page:
- the first prose match (whole word, case-insensitive, with `s`, `es` or `y` to `ies` for plurals, outside code, headings, image alt text and the text of a link to another target) must be the text of a link to the entry;
- accepted targets are `GLOSSARY.md#<anchor>` (relative, from `docs/`), `docs/GLOSSARY.md#<anchor>` (from `README.md`), `/sdlc-foundry/reference/glossary/#<anchor>` and `https://ika100.github.io/sdlc-foundry/reference/glossary/#<anchor>`.

`<rel>:<n>: first use of '<term>' needs a link to the glossary (<target for this page>)`

`docprose` also checks the style guide and the glossary against each other: every term of the style guide's term list (the `Use instead` column and the list under `## Glossary terms`) has a glossary entry. Otherwise: `docs/GLOSSARY.md: no entry for '<term>' of the style guide`.

### Look (AC-225.9 to AC-225.11)

- **Sync transforms** (`lib.mjs`, pure functions, unit-tested):
  - `alertsToAsides(md)` turns `> [!NOTE]` into `:::note`, `[!TIP]` into `:::tip`, `[!WARNING]` into `:::caution` and `[!CAUTION]` into `:::danger`.
  - `regionsToMdx(md)` turns `<!-- steps -->…<!-- /steps -->` (an ordered list) into `<Steps>…</Steps>`, and `<!-- tabs -->`, `<!-- tab: <label> -->`, `<!-- /tabs -->` into `<Tabs><TabItem label="<label>">…</TabItem></Tabs>`. It also writes the imports, turns the remaining HTML comments into MDX comments and escapes `{` `}` `<` in prose outside code.
  - A page with regions is written as `<slug>.mdx`. `site/.gitignore` lists `src/content/docs/get-started.mdx`.
- **Landing** (`index.mdx`): `hero.actions` holds exactly one action, the quickstart (`link: /sdlc-foundry/get-started/`, AC-161.9). A `<CardGrid>` of four `<LinkCard>`s follows, linking Get started (`/sdlc-foundry/get-started/`), Concepts (`/sdlc-foundry/concepts/`), Scenarios (`/sdlc-foundry/scenarios/`) and Guides (`/sdlc-foundry/guides/how-it-works/`).
- **Diagrams**: `docs/img/diagrams/sdlc-loop.svg` (on `concepts/agents.md`), `gitops-promotion.svg` (`concepts/gitops-model.md`, which replaces its mermaid block), `environments.svg` (`concepts/environments.md`) and `domain-model.svg` (`concepts/domain-model.md`).
  - Each uses classes `dg-*` and one internal `<style>` with only `var(--sl-color-*, #fallback)` colours. It has no `<script>`, no external `href` and no `@import`.
  - Each page shows it with `![<alt>](/sdlc-foundry/img/diagrams/<name>.svg)`. The rehype plugin inlines it as `<svg role="img" aria-label="<alt>">` with `<title><alt></title>`.
- **`site/scripts/check-dist.mjs [dist]`** (default `site/dist`), run by `npm run check-dist` after the build in the CI `site` job and in `pages.yml`. It fails on any request URL whose host is not `ika100.github.io`, or that is protocol-relative. Request URLs are:
  - `<script src>`;
  - `<link href>` with `rel` other than `canonical`, `alternate` or `sitemap`;
  - `<img src|srcset>`, `<source src|srcset>`, `<video src|poster>`, `<audio src>`, `<iframe src>`, `<object data>`, `<embed src>`;
  - CSS `url(…)` and `@import` in `.css` files and `<style>`;
  - `import("http…")` and `from "http…"` in `.js`.

  Problem lines are `<file>: third-party request <url>`. The page sources it reads for code-block titles are `<dist>/../src/content/docs/**/*.{md,mdx}`; the copy button is Expressive Code's `div.copy` and the title its `span.title`. It also fails when a page's code block lacks the copy button (`<rel>: code block without a copy button`), or when a block given `title="…"` in its source lacks the title in the output (`<rel>: code block title '<t>' not shown`). The last line is `OK: <n> pages, no third-party request` or `FAIL: <n> problem(s)`.
- **`site/scripts/contrast.mjs`** exports `ratio(fg, bg)` (WCAG 2.x relative luminance) and `themePairs(css)`. `themePairs` reads the `:root` and `:root[data-theme='light']` blocks of `custom.css`, where these variables must be literal hex values: `--sl-color-bg`, `--sl-color-text`, `--sl-color-white` (headings), `--sl-color-text-accent` (links), `--code-fg`, `--code-bg` and `--sl-color-bg-inline-code`. It returns a flat list `[{theme, name, fg, bg, min}]` (`theme` is `dark` or `light`; `name` is `text`, `link`, `inline-code`, `code` or `heading`): text/bg, link/bg, inline code text/inline-code bg and code-fg/code-bg (`min` 4.5) and heading/bg (`min` 3), five per theme. A missing or non-hex variable is an error naming it. `astro.config.mjs` sets `expressiveCode.styleOverrides.codeBackground: 'var(--code-bg)'` and `codeForeground: 'var(--code-fg)'`.

### Media (AC-225.12, rule `media`)

`docs/media.yml`:

```yaml
media:
  - path: site/public/demo/demo-run.cast.gz     # repo path
    kind: recording                             # recording | screenshot
    shows: "cplat system new taskboard.yaml --no-github, devbox run cluster-up, curl …"
    version: 5.31.0                             # platform version of the run
    date: 2026-11-30
```

A missing `docs/media.yml` counts as an empty list. Images on reader pages are `![alt](src)` and `<img … src alt>`. A `src` maps to a repo path: `/sdlc-foundry/img/<p>` and a relative `img/<p>` map to `docs/img/<p>`, and `/sdlc-foundry/demo/<p>` maps to `site/public/demo/<p>`. Problem lines:

- `<rel>:<n>: image <src> has no alt text` (every image, remote and SVG included)
- `<rel>:<n>: image <src> is not in docs/media.yml` (screenshot and recording extensions)
- `docs/media.yml: <path>: <field> missing` / `docs/media.yml: <path>: file does not exist`
- `docs/media.yml: <path>: not used on a reader page`. A `.cast`/`.cast.gz` under `site/public/demo/` is used when a component shown on a reader page loads it (`DemoWalkthrough`).
- `<path>: recording shows <what>`. This comes from scanning the text of each listed `.cast`/`.cast.gz` for:
  - a home path `/(Users|home)/[^/\s]+`;
  - the owner name or email of `.claude-plugin/marketplace.json`;
  - the GitHub owner of this repository, except in `<owner>/sdlc-foundry` and `<owner>.github.io/sdlc-foundry`.

`scripts/scrub-recording.py <in> <out> [--map OLD=NEW]...` rewrites a cast file. It replaces `$HOME` with `~`, and the repository's GitHub owner and the git user (name, email, login from `gh api user` when reachable) with `demo-org` / `demo`, keeping the platform slug. It exits 1 and names what is left when the scan above still finds something.

## Data

- `docs/specs/225-…/record/blocks.md`: a table `| Page | Line | Marker | Result |`, one row per marked block from `docsamples.py list`. The result is `passed`, `fixed: <what was wrong>` or `manual: <reason>`. An `illustration` is `passed` when it parses. An `output` block takes the result of the block before it. The header names the platform version (the latest released version in `docs/CHANGELOG.md`, plus the commit the run used) and the date.
- `record/pages-<group>.md`: a table `| Page | Result |` with `consistent`, `fixed: <what>` or `not checkable: <why>`, and a list of the behaviour statements compared, each with its source (command file, `cplat` module, template, `shapes.yml`, `devbox.json`).
- `record/media.md`: `| File | Kind | Shows | Version | Date | Pages |`, the table of `docs/media.yml` at the run, with the pages that show each.
