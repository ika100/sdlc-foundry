---
paths:
  - "plugins/**"
  - ".claude-plugin/**"
  - "docs/rules/**"
---

# Changing a plugin

- **Bump the version in both places:** `plugins/<name>/.claude-plugin/plugin.json` and its entry in `.claude-plugin/marketplace.json`. Patch for fixes, minor for additions, major only for breaking changes consumers must react to (a renamed command, a removed agent).
- **Do not break the marketplace schema:** every project that pins this repo reads `marketplace.json`. Run `devbox run validate` before you push.
- **No project-specific content in plugin agents,** because all repos share them. It belongs in the Copier template or in the consumer's own `CLAUDE.md`.
- **A rule added to an agent or command prompt needs a register entry and a reason** (`docs/rules/README.md`). `cplat platform rules check` must pass: it also resolves each target a prompt names and refuses an unmarked test pin of prompt wording (test structure, or mark `# interface: <reason>`). Prompts may not grow past the recorded size; raise it only after the benchmark, with `cplat platform rules rebaseline --reason "<why>"`.
- **Commands stay thin:** they run `cplat <command>` (the launcher in `plugins/shared/bin/`, which runs `scripts/cplat`) and relay its output.

## Add an agent

1. Choose the plugin.
2. Write `plugins/<plugin>/agents/<name>.md` with YAML front matter (`name`, `description`, `tools`, `model`) and the system prompt.
3. Update the plugin's README and bump its version (minor).

## Add a slash command

1. Write `plugins/<plugin>/commands/<name>.md` with `description:` front matter and `$ARGUMENTS` in the body.
2. Bump the plugin's version (minor). Consumers get `/<plugin>:<name>` after the release and `/plugin marketplace update`.
