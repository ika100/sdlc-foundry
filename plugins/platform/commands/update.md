---
description: "Pull the latest platform skeleton (CI, Dockerfile, devbox, CLAUDE.md) into this repo on a review branch; --migrate runs the migration a major needs. Usage: /platform:update [--ref <tag>] [--data k=v] [--migrate]"
---

Update the current repo with the platform script. **Request:** $ARGUMENTS

A rule marked **Hard rule:** is never departed from. Any other rule is a practice: where its stated purpose does not apply, depart from it and name each departure and its reason in one line of your report.

`cplat` is on the Bash PATH and runs the platform script at your plugins' version; one call per Bash invocation, its output read whole (never piped into `grep`, `head` or `tail`, because its last lines carry the decisions and next steps; use `--json` where offered):

```bash
cplat platform update <ARGS>
```

With `--ref <tag>`, prefix every call with `CPLAT_REF=<tag>` so the templates come from that release.

**4.x repo.** A repo stamped below 5.0 is refused with one line and a `fix:` that names the 4.x guide; relay both verbatim and do nothing else. `cplat platform update --migrate` runs the migration a major needs; preview it with `--dry-run --migrate`.

**`--migrate` (5.x → 6.0).** A system repo that installs its own operators is refused without it: 6.0 moves them to a cluster repo. A run opens the pull requests (cluster repo, then the system repo and the registration) as the review; relay them and the next step it prints. `--cluster <name>` chooses the cluster repo.

1. **Preview** with `--dry-run`; show it verbatim. Stop on errors (they carry a `fix:` line).
2. **Run** without `--dry-run` (nothing is pushed).
3. **Report** the script's output. Then run the repo's own checks if `devbox` is available (`devbox run quality && devbox run test-fast`) and report failures without fixing them. Relay verbatim the `moved to ci-extra` line, the lines about `.claude/settings.json` entries kept or removed, the `plugins added: …; removed: …` line, every `replaced …` line (a customisation the template overwrote and where it belongs now), the `devbox.json` lines and any `GITOPS_TOKEN` or auto-merge step. With `--json`, an empty `lost` means nothing the repo added was lost. `README.md` is project-owned and left alone; pass on the command that shows the template's version when the output prints it. After a `plugins removed` line or a migration, tell the user that Claude Code needs a restart to load the new plugins.

**Versions.** The update prints a block per environment of the versions that change (`cplat platform versions` shows the whole table). Dev follows the new minor and patch pins; staging and prod keep their held pins until `/resource:upgrade <name> --to <major> --env <env>` moves them. After the PR is merged and synced, run `cplat platform update --verify [--context [ENV=]CTX]` to check the operators once per cluster and every environment; relay its output verbatim.

Never push or open a PR, because the update ends on a review branch the user reviews first; `--migrate` to 6.0 opens PRs as that review. Never edit the update's result by hand, because the template is the source of truth.

> If a platform template, script or command misbehaves (not the user's code), stop, summarize it in two lines and offer `/issue:report`. **Hard rule:** never file an issue without the user's OK, because the platform repository is public; the platform posts only `platform` escalations and milestone comments itself.
