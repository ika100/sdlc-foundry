# Remote slots: build an item on another machine

This guide is for owners who run [the dispatcher](dispatch.md) and want items built on another machine. A plain script there asks for an item, builds it and sends the result back.

The dispatcher sends nothing: you carry two small JSON files, the claim and the outcome, by whatever means you have (a shared folder, `scp`, a queue). Both documents are public: [Public JSON outputs](JSON-OUTPUTS.md) lists their fields.

| Verb | Where it runs | What it does |
|---|---|---|
| `cplat dispatch claim [--lease MINUTES] [--admit CMD]` | the dispatcher's machine | runs one scheduling pass and prints one claim as JSON, or `{"schema": 1, "claim": null, "reason": …}` with exit 0 when nothing can start; the lease is 360 minutes by default (30 to 1440) |
| `cplat dispatch build-claim <claim file> [--out FILE] [--workdir DIR] [--keep]` | any machine with `CLAUDE_CODE_OAUTH_TOKEN` (or `ANTHROPIC_API_KEY`) and either `GH_TOKEN` (or `GITHUB_TOKEN`) or a `gh` login in the folder `GH_CONFIG_DIR` names | clones the repository, builds the item with `cplat headless`, pushes the branch and writes the outcome file; it needs no dispatcher state |
| `cplat dispatch report-claim <outcome file>` | the dispatcher's machine | books the usage, stores the run records and carries out the outcome |

The script in the middle is a loop:

<!-- sample: manual: needs a second machine and a transport of your own -->
```bash
cplat dispatch claim --repo /srv/shop-api > claim.json
grep -q '"claim": null' claim.json || {
  scp claim.json slot:/tmp/claim.json
  ssh slot cplat dispatch build-claim /tmp/claim.json --out /tmp/outcome.json
  scp slot:/tmp/outcome.json outcome.json
  cplat dispatch report-claim outcome.json --repo /srv/shop-api
}
```

**Slots and leases.** A claim takes one of the `slots` of the policy, next to local units. Its lease runs out after the lease time, and there is no renewal. A lease that ran out frees the slot and counts as an unfinished end. `status` shows it as `lease expired`, and the day's total shows `usage unknown` for that unit. Starts are never held for it. The second loss in a row makes the item `stuck`.

**GitHub login.** A token in a variable cannot change during a build. For builds longer than the token lives, point `GH_CONFIG_DIR` at a folder of your own. Its `hosts.yml` holds the token (`gh auth login --insecure-storage`, or write the file). Replace the token there whenever you like: the next push and the next `gh` call use it. A login in your own default `gh` folder never counts. With both a variable and a login given, the variable wins, and the build prints a `note:` line. The Claude credential stays a variable.

<!-- sample: manual: a hosts.yml in a folder GH_CONFIG_DIR names on the slot -->
```yaml
github.com:
    user: some-bot
    oauth_token: <token>
```

A report that arrives after the lease ran out exits 3: its usage is booked and its run records are stored, but no item changes. A report that was already booked exits 0 and books nothing.

**Admission step.** Before an item is handed out, the dispatcher can ask a command of yours whether to hand it out (`--admit CMD`, else `CPLAT_DISPATCH_ADMIT`). The command reads a JSON request on stdin and prints `{"admit": true, "value": "…"}` or `{"admit": false, "reason": "…"}`. A decline does not count as an attempt: the item stays ready and the next one is tried. The `value` is copied into the claim, and the outcome must give it back, else the report is refused. The step may also replace the frozen title and body of an issue.

Without a step, every item is approved. An issue's title and body are frozen when it is claimed, and the slot builds only from that text.

**Progress.** A unit's progress is its branch on GitHub. The claim names the branch and the commit to go on from, so a fresh slot can replace one that was lost or stopped. A ship unit also keeps a checkpoint file on its branch, so no finished task runs twice. A person's answer to a stopped remote item goes into the [spec](GLOSSARY.md#spec) or the issue with `cplat dispatch answer`, and the next claim carries it.

**What stays on the dispatcher.** The slot never merges. When a build ends `ready-to-land`, the dispatcher lands the pull request under its own merge lock, which a slot on another machine could not share. Budget, usage limits, escalations, needs and notifications stay there too. A usage limit that ends a slot holds every start, and an escalated unit raises the same need as a local one.

Back to [the dispatcher](dispatch.md).
