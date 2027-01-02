# Public JSON outputs of cplat

A tool that watches or operates an [instance](GLOSSARY.md#instance) can read the JSON that `cplat` prints. Six outputs, two documents and the lines of `cplat events` are public: this page lists every field a tool may rely on, and a test holds them to it.

## Rules

- Every other `--json` output of `cplat` is internal and may change in any release.
- A field may be added to a public output in any release; consumers ignore fields they do not know.
- Removing or renaming a field, changing its type, or changing its meaning raises that output's `schema` number. The change gets a changelog entry that names the output and its new number.
- A release serves one schema per output. No flag selects an older one, so consumers pin a release.
- How to read the tables:
  - A path joins keys with `.`, and `name[]` stands for each item of the list `name`. So `slots.units[].phase` is the `phase` key of every item of `slots.units`.
  - The types are `string`, `integer` (never a boolean), `number` (an integer or a decimal), `boolean`, `object` and `array`.
  - The Null column says `no` when the key is always there and never null. It says `yes` when the key is always there and may be null. It says `absent` when the key may be missing and is never null when it is there.
  - A row of type `object` or `array` without child rows promises the key and its type, not what is inside.
  - The fields of a null or missing parent, and of the items of an empty list, are not promised.

## `cplat next --json`

Schema: 1

The screen of what waits for a person and what runs, with the questions to ask and the drafts to read.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this output. |
| `repo` | string | no | The repository the screen is about. |
| `shape` | string | yes | The shape of the repository, null when it has none. |
| `attended` | boolean | no | False in a headless session, true when a person is at the keyboard. |
| `shown_at` | string | no | When the screen was built, as a UTC time stamp. |
| `bar` | object | no | The progress bar of the flow. |
| `bar.steps` | array | no | The steps of the bar in order. |
| `bar.steps[].n` | integer | no | The position of the step, from 1. |
| `bar.steps[].name` | string | no | The name of the step. |
| `bar.steps[].what` | string | no | What the step does, in a few words. |
| `bar.steps[].state` | string | no | The state of the step, such as done, here, running or waiting. |
| `bar.label` | string | yes | The line that says where the flow stands, null when there is none. |
| `screen` | string | no | The text screen as printed without `--json`. |
| `waiting` | object | no | What waits for a person. |
| `waiting.group` | string | yes | The kind of group shown now, null when nothing waits. |
| `waiting.items` | array | no | The ids of the items of the shown group, oldest first. |
| `waiting.items[]` | string | no | The id of one waiting item. |
| `waiting.also` | object | no | The count of waiting items of every other kind, keyed by kind. |
| `waiting.later` | integer | no | How many items were put off with `--later`. |
| `waiting.entries` | array | no | The items of the shown group, in the order of `waiting.items`. |
| `waiting.entries[].id` | string | no | The id of the item. |
| `waiting.entries[].kind` | string | no | The kind of the item, as in `cplat needs --json`. |
| `waiting.entries[].object` | object | no | What the item is about, as `items[].object` of `cplat needs --json`; not promised here. |
| `waiting.entries[].reason` | string | no | Why the item waits, in one line. |
| `waiting.entries[].command` | string | yes | The command that settles the item, null when there is none. |
| `waiting.roadmap` | object | absent | The roadmap entry of the shown items that have one, keyed by item id; the inner keys are not promised. |
| `running` | array | no | The work that is running now. |
| `running[].what` | string | yes | What runs. |
| `running[].step` | string | yes | The step the work is in. |
| `running[].bar_step` | string | yes | The name of the bar step the work belongs to. |
| `drafts` | array | no | The drafts of the shown group, to read before answering. |
| `drafts[].id` | string | no | The id of the waiting item of the draft. |
| `drafts[].spec` | string | no | The id of the specification. |
| `drafts[].title` | string | yes | The title of the draft. |
| `drafts[].problem` | string | yes | The problem the draft states. |
| `drafts[].assumptions` | array | no | The assumptions the draft makes. |
| `drafts[].assumptions[]` | string | no | One assumption. |
| `drafts[].pr` | integer | yes | The number of the draft's pull request, null when it has none. |
| `judgement_wanted` | boolean | no | True when a person is asked to judge drafts or items. |
| `questions` | array | no | The questions of the shown page, to put to the person. |
| `page` | object | no | Which page of questions this is. |
| `page.n` | integer | no | The number of this page, from 1. |
| `page.of` | integer | no | The number of pages. |
| `page.text` | string | no | A short text such as `page 1 of 2`, empty with one page. |
| `unavailable` | array | no | The sources that could not be read. |
| `unavailable[].source` | string | no | The name of the source. |
| `unavailable[].error` | string | no | The first line of the error. |
| `unavailable[].kinds` | array | absent | The kinds of items the missing source hides. |
| `unavailable[].kinds[]` | string | no | One kind of item. |
| `build` | object | yes | The state of the build that runs, null when none does. |
| `judge_items` | array | no | The items a person is asked to judge. |
| `how` | string | no | Instructions for the agent session that shows the screen. |

## `cplat needs --json`

Schema: 1

What waits for a person across a [system](GLOSSARY.md#system) or a repository: items, the issues and the releases around them, and the sources that failed.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this output. |
| `system` | string | no | The name of the system, or of the repository without one. |
| `read_at` | string | no | When the document was built, as a UTC time stamp. |
| `items` | array | no | The items that wait for a person, oldest first. |
| `items[].id` | string | no | The id of the item, unique in the document. |
| `items[].kind` | string | no | The kind: answer, approve, escalation, triage, promote, review, budget, stuck, idle, slow or hold (a hold a caller raised with `cplat dispatch hold`). |
| `items[].stage` | string | no | The stage of the flow the item belongs to. |
| `items[].object` | object | no | What the item is about. |
| `items[].object.type` | string | no | The type of the object: spec, run, issue, dispatch or another. |
| `items[].object.repo` | string | yes | The repository of the object. |
| `items[].object.spec` | string | yes | The specification id, when the object has one. |
| `items[].object.run_id` | string | yes | The run id, when the object is a run. |
| `items[].object.issue` | integer | yes | The issue number, when the object is an issue. |
| `items[].object.component` | string | yes | The component name, when the object is one. |
| `items[].object.version` | string | yes | The version, when the object is a release. |
| `items[].object.pr` | integer | yes | The pull request number, when the object has one. |
| `items[].object.url` | string | yes | The link to the object. |
| `items[].object.shape` | string | absent | The shape of the object's repository, when it is known. |
| `items[].object.detail` | object | absent | Facts of a triage issue; the keys differ by kind and are not promised. |
| `items[].since` | string | no | Since when the item waits, as a UTC time stamp. |
| `items[].cause` | string | absent | The cause class of the stop, on escalation items. |
| `items[].cwd_repo` | string | yes | The repository to run the command in. |
| `items[].reason` | string | no | Why the item waits, in one line. |
| `items[].command` | string | yes | The command that settles the item, null when there is none. |
| `items[].consequence` | object | yes | What happens when the item is settled; the keys depend on the kind. |
| `items[].consequence.questions` | integer | absent | The number of open questions of a draft. |
| `items[].consequence.repos` | array | absent | The repositories an approval touches. |
| `items[].consequence.repos[]` | string | no | One repository. |
| `items[].consequence.unattended` | array | absent | The steps that run without a person after an approval. |
| `items[].consequence.unattended[]` | string | no | One step. |
| `items[].consequence.deployed` | boolean | absent | Whether an escalated run had deployed anything. |
| `items[].consequence.specs` | array | absent | The specifications a promotion carries. |
| `items[].consequence.specs[]` | string | no | The id of one specification. |
| `items[].way_back` | object | yes | How to undo the step, null when there is no way back. |
| `items[].way_back.text` | string | absent | The way back, in one sentence. |
| `issues` | array | no | The untracked issues, open or closed within the window; empty without a system. |
| `issues[].repo` | string | no | The repository of the issue. |
| `issues[].number` | integer | no | The issue number. |
| `issues[].title` | string | no | The title of the issue. |
| `issues[].labels` | array | no | The label names of the issue. |
| `issues[].labels[]` | string | no | One label name. |
| `issues[].state` | string | no | The state: open or closed. |
| `issues[].created_at` | string | no | When the issue was opened. |
| `issues[].closed_at` | string | yes | When the issue was closed, null while it is open. |
| `issues[].url` | string | no | The link to the issue. |
| `issues[].engine` | string | yes | The name of the engine that raised the issue, null for other issues. |
| `issues[].signal` | object | yes | The facts of an engine issue, null when the issue has none. |
| `issues[].signal.component` | string | no | The component the signal is about. |
| `issues[].signal.environment` | string | no | The environment the signal was seen in. |
| `issues[].signal.category` | string | no | The category of the signal. |
| `issues[].signal.criticality` | string | no | The criticality of the signal. |
| `issues[].signal.dedupe_key` | string | no | The key that joins repeated signals. |
| `issues[].signal.seen` | integer | no | How often the signal was seen. |
| `issues[].signal.first_seen` | string | no | When it was seen first. |
| `issues[].signal.last_seen` | string | no | When it was seen last. |
| `issues[].signal.engine` | string | no | The engine that sent the signal. |
| `issues[].signal.evidence` | array | no | The evidence links of the signal. |
| `issues[].signal.evidence[].text` | string | no | What the evidence shows. |
| `issues[].signal.evidence[].url` | string | no | The link to the evidence. |
| `issues[].signal.triage` | object | yes | The triage result, null before triage. |
| `issues[].signal.triage.route` | string | no | The route chosen for the issue. |
| `issues[].signal.triage.confidence` | number | no | How sure the triage is, from 0 to 1. |
| `issues[].signal.triage.suspected_files` | array | no | The files the triage suspects. |
| `issues[].signal.triage.suspected_files[]` | string | no | The path of one file. |
| `issues[].signal.policy` | object | yes | The policy decision, null before one. |
| `issues[].signal.policy.level` | string | no | The autonomy level that applied. |
| `issues[].signal.policy.decision` | string | no | What the policy decided. |
| `issues[].signal.policy.commit` | string | no | The commit the decision refers to. |
| `releases` | array | no | The releases of the components within the window; empty without a system. |
| `releases[].repo` | string | no | The repository of the release. |
| `releases[].component` | string | no | The component name. |
| `releases[].tag` | string | no | The tag of the release. |
| `releases[].published_at` | string | no | When the release was published. |
| `releases[].url` | string | no | The link to the release. |
| `unavailable` | array | no | The sources that could not be read. |
| `unavailable[].source` | string | no | The name of the source. |
| `unavailable[].error` | string | no | The first line of the error. |
| `unavailable[].kinds` | array | no | The kinds of items the missing source hides. |
| `unavailable[].kinds[]` | string | no | One kind of item. |

## `cplat dispatch status --json`

Schema: 1

The state of one repository's dispatcher: its loop, slots, queue, held and escalated items, budget and plan usage, why slots stay free, what each queued item waits for and what needs a person.

`waiting` always lists every queued item, with or without `--all` in the text view. Each row of `slots.remote[]` also carries `tasks`, `last_activity` and `quiet_minutes`, always null: a remote claim has no local worktree to read.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this output. |
| `repo` | string | no | The repository the dispatcher serves. |
| `loop` | object | no | The dispatcher loop. |
| `loop.running` | boolean | no | Whether the loop runs. |
| `loop.pid` | integer | yes | The process id of the loop, null when it does not run. |
| `paused` | string | yes | Since when the dispatcher is paused, null when it is not. |
| `drained_since` | string | yes | When the current drain was over (UTC), null when no drain is over. |
| `slots` | object | no | The slots for parallel work. |
| `slots.total` | integer | no | The number of slots. |
| `slots.ship` | object | no | The ship units against `ship_slots`. |
| `slots.ship.total` | integer | no | The ship units allowed at once (`ship_slots`, at most the slots). |
| `slots.ship.running` | integer | no | The ship units not ended, remote claims included. |
| `slots.ship.claims` | integer | no | Of those, the remote claims under a live lease. |
| `slots.ship.cap` | integer | no | The ship units the cycle allows now, at most `total`. |
| `slots.ship.cap_reason` | string | yes | Why `cap` is below `total`: `pace`; null otherwise. |
| `slots.ship.configured` | boolean | no | True when the policy file sets `ship_slots`. |
| `slots.units` | array | no | The units that hold a slot. |
| `slots.units[].slot` | integer | no | The slot the unit holds. |
| `slots.units[].unit` | string | no | The name of the unit. |
| `slots.units[].item` | string | no | The issue or specification the unit works on. |
| `slots.units[].kind` | string | no | The kind of work: fix or ship. |
| `slots.units[].mode` | string | no | How the unit works: single or team. |
| `slots.units[].phase` | string | no | The unit's phase: running, paused, landing, or a ship phase. |
| `slots.units[].since` | string | yes | When the unit started. |
| `slots.units[].tokens` | integer | yes | The tokens the unit used, null while unknown. |
| `slots.units[].pid` | integer | no | The process id of the unit. |
| `slots.units[].log` | string | yes | The path of the unit's log file. |
| `slots.units[].pr` | string | yes | The link to the unit's pull request, null before one exists. |
| `slots.units[].title` | string | yes | The issue or specification title, null when unknown. |
| `slots.units[].tasks` | object | yes | The plan tasks of the unit, null without a plan. |
| `slots.units[].tasks.done` | integer | no | The tasks that are done. |
| `slots.units[].tasks.total` | integer | no | All tasks of the plan. |
| `slots.units[].last_activity` | string | yes | Local time of the newest log write, commit, phase or task change; null when none is known. |
| `slots.units[].quiet_minutes` | integer | yes | Minutes without activity when 30 or more and the unit can be quiet; else null. |
| `slots.units[].wait` | string | yes | The command of a recorded wait that still runs in the unit's worktree, else null. |
| `slots.units[].paused_at` | object | absent | Where a paused unit stands; present only while the unit is paused. |
| `slots.units[].paused_at.phase` | string | yes | The phase the unit stopped in. |
| `slots.units[].paused_at.checkpoint` | string | yes | The commit of the unit's last finished step. |
| `slots.manual` | array | no | The slots that manual `cplat headless` runs hold. |
| `slots.manual[].command` | string | no | The command that holds the slot. |
| `slots.manual[].pid` | integer | no | Its process id. |
| `slots.manual[].since` | string | no | Since when it holds the slot. |
| `slots.manual[].checkout` | string | yes | The checkout it works in. |
| `slots.remote` | array | absent | The claims that hold an item on a remote slot; present once the repository has a claim. |
| `slots.remote[].claim_id` | string | no | The id of the claim. |
| `slots.remote[].unit` | string | no | The name of the unit. |
| `slots.remote[].item` | string | no | The issue or specification the claim works on. |
| `slots.remote[].kind` | string | no | The kind of work: fix or ship. |
| `slots.remote[].slot` | integer | no | The slot the claim holds. |
| `slots.remote[].phase` | string | no | The phase of the claim: building or landing. |
| `slots.remote[].claimed_at` | string | no | When the claim was handed out. |
| `slots.remote[].lease_expires_at` | string | no | When the lease of the claim runs out. |
| `slots.remote[].pr` | string | yes | The link to the pull request, null before one is reported. |
| `slots.remote[].title` | string | yes | The title of the claimed item, null when unknown. |
| `slots.expired` | array | absent | The leases that ran out today; present once the repository has a claim. |
| `slots.expired[].claim_id` | string | no | The id of the claim. |
| `slots.expired[].unit` | string | no | The name of the unit. |
| `slots.expired[].item` | string | no | The issue or specification of the claim. |
| `slots.expired[].expired_at` | string | yes | When the lease was found lost. |
| `queue` | array | no | The items the last cycle queued. |
| `queue[].item` | string | no | The queued issue or specification. |
| `queue[].kind` | string | no | The kind of work: fix or ship. |
| `queue[].mode` | string | no | How the work will run: single or team. |
| `queue[].roadmap` | string | absent | The roadmap entry of the item, when it has one. |
| `held` | array | no | The items the last cycle held back. |
| `held[].item` | string | no | The held issue or specification. |
| `held[].reason` | string | no | Why it is held, as a short key. |
| `held[].detail` | string | yes | The detail of the reason. |
| `held[].roadmap` | string | absent | The roadmap entry of the item, when it has one. |
| `escalated` | array | no | The units that stopped today and need a person. |
| `escalated[].unit` | string | no | The name of the unit. |
| `escalated[].item` | string | no | The issue or specification of the unit. |
| `escalated[].kind` | string | no | The kind of work. |
| `escalated[].label` | string | no | A short label such as `escalated: code`. |
| `escalated[].cause` | string | yes | The cause class of the stop. |
| `escalated[].reason` | string | no | Why the unit stopped, possibly empty. |
| `escalated[].ended_at` | string | yes | When the unit stopped. |
| `escalated[].log` | string | yes | The path of the unit's log file. |
| `watchdog` | array | no | The open watchdog notices of the dispatcher: idle slots, slow units, reminders. |
| `watchdog[].kind` | string | no | idle, slow or reminder. |
| `watchdog[].item` | string | no | The first waiting item, the unit, or the item reminded of. |
| `watchdog[].since` | string | no | Since when the notice is open. |
| `watchdog[].text` | string | no | The notice in one line. |
| `tokens` | object | no | The token budget of today. |
| `tokens.day` | string | no | The day the numbers are for. |
| `tokens.used` | integer | no | The tokens used today. |
| `tokens.limit` | integer | yes | The daily token limit, null without one. |
| `tokens.raised` | boolean | no | Whether the limit was raised for today. |
| `tokens.unknown` | array | no | The units whose token use is unknown today. |
| `tokens.unknown[]` | string | no | The name of one unit. |
| `last_cycle` | string | yes | When the last cycle ran, null before the first. |
| `starts` | object | no | Whether a cycle may start units now. |
| `starts.allowed` | boolean | no | True when nothing holds starts. |
| `starts.why_not` | string | yes | The key of the hold (`paused`, `drain`, `plan window` and so on), null when allowed. |
| `starts.text` | string | yes | The text of the hold, null when allowed. |
| `idle` | object | yes | Why slots stay free; null when no slot is free. |
| `idle.free` | integer | no | The free slots. |
| `idle.total` | integer | no | All slots. |
| `idle.reason` | string | no | One of `paused`, `draining`, `start-hold`, `pace-band`, `first-reading`, `ship-slots`, `overlaps`, `nothing-ready`. |
| `idle.text` | string | no | The reason in words. |
| `waiting` | array | no | Every queued item of the last cycle in queue order; empty before the first cycle. |
| `waiting[].position` | integer | no | The 1-based place in the queue. |
| `waiting[].item` | string | no | The queued issue or specification. |
| `waiting[].kind` | string | no | The kind of work: fix or ship. |
| `waiting[].title` | string | no | The title of the item, possibly empty. |
| `waiting[].waits_for` | object | no | What the item waits for. |
| `waiting[].waits_for.group` | string | no | One of `line`, `slots`, `other-work`, `checks`. |
| `waiting[].waits_for.reason` | string | no | The reason as a short key. |
| `waiting[].waits_for.text` | string | no | The reason in words. |
| `waiting[].roadmap` | string | absent | The roadmap entry of the item, when it has one. |
| `needs_you` | array | no | The items that need a person. |
| `needs_you[].item` | string | no | The issue or specification, or `-` without one. |
| `needs_you[].kind` | string | no | The kind of need. |
| `needs_you[].since` | string | no | Since when the need stands. |
| `needs_you[].reason` | string | no | Why a person is needed. |
| `needs_you[].command` | string | no | The command that answers it. |
| `needs_you[].cause` | string | absent | The cause class of the stop, when one is known. |
| `needs_you[].questions` | array | absent | The questions of the stop (`key`, `text`, `answered`), when it has any. |
| `today` | object | no | The counts of today. |
| `today.delivered` | integer | no | The units delivered today. |
| `today.escalated` | integer | no | The units escalated today. |
| `release_hold` | object | yes | The hold a release puts on new starts, null without one; the inner keys are not promised. |
| `platform` | object | yes | The platform checkout the dispatcher runs; the inner keys are not promised. |
| `host` | object | no | The machine's load against the host limits of the policy. |
| `host.load` | number | no | The 5-minute load average, one decimal. |
| `host.max_load` | number | no | `host.max_load` of the policy, else the CPU cores. |
| `host.free_gib` | number | yes | The available memory in GiB, one decimal; null when it cannot be read. |
| `host.min_free_gib` | number | no | `host.min_free_memory` of the policy (GiB). |
| `host.busy` | boolean | no | True when a cycle would hold a start as `host busy` now. |
| `plan` | object | yes | The plan usage, null in mode cost. |
| `plan.source` | string | no | Where the usage comes from: reading, estimate, limit or unknown. |
| `plan.read_at` | string | yes | When the usage was read. |
| `plan.five_hour` | object | no | The five hour window. |
| `plan.five_hour.used` | number | yes | The share used, in percent. |
| `plan.five_hour.resets_at` | string | yes | When the window resets. |
| `plan.five_hour.stop` | number | no | The share at which starts stop, in percent. |
| `plan.seven_day` | object | no | The seven day window. |
| `plan.seven_day.used` | number | yes | The share used, in percent. |
| `plan.seven_day.resets_at` | string | yes | When the window resets. |
| `plan.seven_day.pace` | number | yes | The share that an even use would have reached by now, in percent. |
| `plan.seven_day.target` | number | no | The share the dispatcher aims for, in percent. |
| `plan.filler` | boolean | no | Whether only filler work may start. |
| `plan.hold` | string | yes | Why starts are held, null when they are not. |
| `plan.max_running` | integer | yes | The most units that may run, null without such a cap. |
| `plan.limit_until` | string | yes | Until when a usage limit holds, null without one. |
| `plan.origin` | string | yes | Which session wrote the reading: statusline or headless, null when unknown. |
| `plan.first_reading` | boolean | no | True while no reading has arrived yet. |
| `plan.new_reading` | boolean | no | True while the newest reading is older than 30 minutes and has no calibration: one unit runs until a new reading. |
| `cost` | object | no | The cost of today and this month. |
| `cost.day` | string | no | The day the numbers are for. |
| `cost.used_usd` | number | no | The cost of today in US dollars. |
| `cost.limit_usd` | number | yes | The daily cost limit, null without one. |
| `cost.month_used_usd` | number | no | The cost of this month in US dollars. |
| `cost.month_limit_usd` | number | yes | The monthly cost limit, null without one. |
| `hints` | array | no | Advice on the budget, in sentences. |
| `hints[]` | string | no | One hint. |
| `warnings` | array | no | Warnings on the budget, in sentences. |
| `warnings[]` | string | no | One warning. |

## `cplat dispatch plan --json`

Schema: 1

What the next cycle of a repository's dispatcher would do: the policy, the budget, the free slots and each candidate with its verdict.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this output. |
| `repo` | string | no | The repository the dispatcher serves. |
| `read_at` | string | no | When the plan was computed. |
| `policy` | object | no | The dispatcher policy in effect. |
| `policy.file` | string | yes | The policy file, null when the repository has none. |
| `policy.values` | object | no | The policy values by key; the keys are not promised here. |
| `policy.defaulted` | array | no | The keys that take their default. |
| `policy.defaulted[]` | string | no | One key. |
| `policy.unset` | array | no | The keys that have no value. |
| `policy.unset[]` | string | no | One key. |
| `policy.usage_hint` | array | no | The usage of the last days, as a hint for the limits. |
| `policy.usage_hint[].day` | string | no | The day. |
| `policy.usage_hint[].tokens` | integer | no | The tokens used that day. |
| `policy.usage_hint[].usd` | number | no | The cost of that day in US dollars. |
| `tokens` | object | no | The token budget of today. |
| `tokens.day` | string | no | The day the numbers are for. |
| `tokens.used` | integer | no | The tokens used today. |
| `tokens.limit` | integer | yes | The daily token limit, null without one. |
| `tokens.raised` | boolean | no | Whether the limit was raised for today. |
| `tokens.unknown` | array | no | The units whose token use is unknown today. |
| `tokens.unknown[]` | string | no | The name of one unit. |
| `starts` | object | no | Whether new units may start. |
| `starts.allowed` | boolean | no | True when new units may start. |
| `starts.why_not` | string | yes | The short reason starts are blocked, null when allowed. |
| `starts.text` | string | yes | The reason in a sentence, null when allowed. |
| `plan` | object | yes | The plan usage, null in mode cost. |
| `plan.source` | string | no | Where the usage comes from: reading, estimate, limit or unknown. |
| `plan.read_at` | string | yes | When the usage was read. |
| `plan.five_hour` | object | no | The five hour window. |
| `plan.five_hour.used` | number | yes | The share used, in percent. |
| `plan.five_hour.resets_at` | string | yes | When the window resets. |
| `plan.five_hour.stop` | number | no | The share at which starts stop, in percent. |
| `plan.seven_day` | object | no | The seven day window. |
| `plan.seven_day.used` | number | yes | The share used, in percent. |
| `plan.seven_day.resets_at` | string | yes | When the window resets. |
| `plan.seven_day.pace` | number | yes | The share that an even use would have reached by now, in percent. |
| `plan.seven_day.target` | number | no | The share the dispatcher aims for, in percent. |
| `plan.filler` | boolean | no | Whether only filler work may start. |
| `plan.hold` | string | yes | Why starts are held, null when they are not. |
| `plan.max_running` | integer | yes | The most units that may run, null without such a cap. |
| `plan.limit_until` | string | yes | Until when a usage limit holds, null without one. |
| `plan.origin` | string | yes | Which session wrote the reading: statusline or headless, null when unknown. |
| `plan.first_reading` | boolean | no | True while no reading has arrived yet. |
| `plan.new_reading` | boolean | no | True while the newest reading is older than 30 minutes and has no calibration: one unit runs until a new reading. |
| `cost` | object | no | The cost of today and this month. |
| `cost.day` | string | no | The day the numbers are for. |
| `cost.used_usd` | number | no | The cost of today in US dollars. |
| `cost.limit_usd` | number | yes | The daily cost limit, null without one. |
| `cost.month_used_usd` | number | no | The cost of this month in US dollars. |
| `cost.month_limit_usd` | number | yes | The monthly cost limit, null without one. |
| `hints` | array | no | Advice on the budget, in sentences. |
| `hints[]` | string | no | One hint. |
| `warnings` | array | no | Warnings on the budget, in sentences. |
| `warnings[]` | string | no | One warning. |
| `slots` | object | no | The slots for parallel work. |
| `slots.total` | integer | no | The number of slots. |
| `slots.ship` | object | no | The ship units against `ship_slots`. |
| `slots.ship.total` | integer | no | The ship units allowed at once (`ship_slots`, at most the slots). |
| `slots.ship.running` | integer | no | The ship units not ended, remote claims included. |
| `slots.ship.claims` | integer | no | Of those, the remote claims under a live lease. |
| `slots.ship.cap` | integer | no | The ship units the cycle allows now, at most `total`. |
| `slots.ship.cap_reason` | string | yes | Why `cap` is below `total`: `pace`; null otherwise. |
| `slots.ship.configured` | boolean | no | True when the policy file sets `ship_slots`. |
| `slots.running` | integer | no | The slots in use. |
| `slots.free` | integer | no | The slots free. |
| `slots.manual` | array | no | The slots that manual `cplat headless` runs hold. |
| `slots.manual[].command` | string | no | The command that holds the slot. |
| `slots.manual[].pid` | integer | no | Its process id. |
| `slots.manual[].since` | string | no | Since when it holds the slot. |
| `slots.manual[].checkout` | string | yes | The checkout it works in. |
| `slots.remote` | array | absent | The claims that hold an item on a remote slot; present once the repository has a claim. |
| `slots.remote[].claim_id` | string | no | The id of the claim. |
| `slots.remote[].unit` | string | no | The name of the unit. |
| `slots.remote[].item` | string | no | The issue or specification the claim works on. |
| `slots.remote[].kind` | string | no | The kind of work: fix or ship. |
| `slots.remote[].slot` | integer | no | The slot the claim holds. |
| `slots.remote[].phase` | string | no | The phase of the claim: building or landing. |
| `slots.remote[].claimed_at` | string | no | When the claim was handed out. |
| `slots.remote[].lease_expires_at` | string | no | When the lease of the claim runs out. |
| `slots.remote[].pr` | string | yes | The link to the pull request, null before one is reported. |
| `candidates` | array | no | The issues and specifications the dispatcher looked at. |
| `candidates[].item` | string | no | The issue or specification. |
| `candidates[].key` | string | no | A stable key of the item. |
| `candidates[].kind` | string | no | The kind of work: fix or ship. |
| `candidates[].title` | string | no | The title of the item. |
| `candidates[].verdict` | string | no | The verdict: ready or held. |
| `candidates[].reason` | string | yes | Why the item is held, null when it is ready. |
| `candidates[].detail` | string | yes | The detail of the reason. |
| `candidates[].mode` | string | yes | How the work would run, null when held. |
| `candidates[].slot` | integer | yes | The slot the work would take, null when none is chosen. |
| `candidates[].premise` | string | yes | Whether the premise of the issue was checked and holds. |
| `candidates[].approve` | string | yes | How a draft would be approved, null for other items. |
| `candidates[].filler` | boolean | no | Whether the item counts as filler work. |
| `candidates[].roadmap` | string | absent | The roadmap entry of the item, when it has one. |
| `unavailable` | array | no | The sources that could not be read. |
| `unavailable[].source` | string | no | The name of the source. |
| `unavailable[].error` | string | no | The first line of the error. |
| `roadmap` | object | absent | The roadmap file, present when the plan read one. |
| `roadmap.file` | string | no | The path of the roadmap file. |
| `roadmap.used` | boolean | no | Whether the policy ranks by the roadmap. |
| `roadmap.note` | string | yes | A note on how to use the roadmap, null when it is used. |

## `cplat dispatch report --json`

Schema: 1

What a repository's dispatcher delivered, escalated and held, for each of the last days, newest first.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this output. |
| `days` | array | no | One entry for each day with something to report. |
| `days[].day` | string | no | The day, as a date. |
| `days[].delivered` | array | no | The units that finished with a pull request. |
| `days[].delivered[].item` | string | no | The issue or specification. |
| `days[].delivered[].unit` | string | no | The name of the unit. |
| `days[].delivered[].pr` | string | yes | The link to the pull request. |
| `days[].delivered[].tokens` | integer | yes | The tokens the unit used, null when unknown. |
| `days[].escalated` | array | no | The units that stopped and needed a person. |
| `days[].escalated[].item` | string | no | The issue or specification. |
| `days[].escalated[].unit` | string | no | The name of the unit. |
| `days[].escalated[].reason` | string | yes | Why the unit stopped. |
| `days[].held` | array | no | The items held back that day. |
| `days[].held[].item` | string | no | The held issue or specification. |
| `days[].held[].reason` | string | no | Why it was held. |
| `days[].tokens` | integer | no | The tokens used that day. |
| `days[].usage_unknown` | array | no | The units of that day whose lease ran out without a report, so their usage is unknown. |
| `days[].usage_unknown[]` | string | no | The name of one unit. |

## `cplat runs --json`

Schema: 1

The active and recent runs, one row for each, read from this machine's records and from the run store when one is set.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this output. |
| `read_at` | string | no | When the list was built, as a UTC time stamp. |
| `store` | object | no | The state of the run store. |
| `store.state` | string | no | The state of the store: ok, unset, unreachable or another. |
| `store.detail` | string | yes | The repository of the store, or the reason it cannot be read. |
| `runs` | array | no | The runs, active ones first, then the newest finished ones. |
| `runs[].run_id` | string | no | The id of the run. |
| `runs[].kind` | string | no | The kind of run: ship, build, fix or another. |
| `runs[].level` | string | no | The level: component or system. |
| `runs[].spec` | string | yes | The specification the run serves. |
| `runs[].repo` | string | yes | The repository of the run. |
| `runs[].parent` | string | yes | The id of the run that started this one. |
| `runs[].children` | array | no | The ids of the runs this run started. |
| `runs[].children[]` | string | no | The id of one run. |
| `runs[].phase` | string | no | The phase the run is in, or done or escalated. |
| `runs[].stopped_in` | string | yes | The phase a stopped run stopped in. |
| `runs[].stage` | string | no | The stage of the flow the run is in. |
| `runs[].stopped` | boolean | no | Whether the run stopped before its end. |
| `runs[].active` | boolean | no | Whether the run is still going. |
| `runs[].started_at` | string | no | When the run started. |
| `runs[].ended_at` | string | yes | When the run ended, null while it goes. |
| `runs[].outcome` | string | yes | How the run ended, null while it goes. |
| `runs[].escalation` | object | yes | Why a run stopped for a person, null otherwise. |
| `runs[].escalation.reason` | string | no | The reason, in one line. |
| `runs[].escalation.cause` | string | yes | The cause class of the stop. |
| `runs[].escalation.summary` | string | no | The same reason, for display. |
| `runs[].failure` | object | yes | What failed, null for a run that did not fail. |
| `runs[].failure.check` | string | yes | The check that failed. |
| `runs[].failure.test` | string | yes | The first changed test file. |
| `runs[].failure.criterion` | string | yes | The first acceptance criterion involved. |
| `runs[].failure.error` | string | yes | The last line of the error excerpt. |
| `runs[].failure.excerpt` | array | no | The last lines of the error output. |
| `runs[].failure.excerpt[]` | string | no | One line. |
| `runs[].failure.log` | string | yes | The path of the recovery snapshot. |
| `runs[].failure.diagnosis` | string | no | What the platform makes of the failure, in a sentence. |
| `runs[].budget` | object | no | The budget of the run. |
| `runs[].budget.used` | object | no | What the run has used. |
| `runs[].budget.used.minutes` | integer | no | The minutes used. |
| `runs[].budget.used.invocations` | integer | no | The agent calls used. |
| `runs[].budget.used.reruns` | integer | no | The reruns used. |
| `runs[].budget.used.cost` | number | yes | The cost in US dollars, null when unknown. |
| `runs[].budget.limit` | object | no | The limits of the run. |
| `runs[].budget.limit.minutes` | integer | no | The minutes allowed. |
| `runs[].budget.limit.invocations` | integer | no | The agent calls allowed. |
| `runs[].budget.limit.reruns` | integer | no | The reruns allowed. |
| `runs[].budget.limit.cost` | number | no | The cost allowed in US dollars. |
| `runs[].budget.exhausted` | string | yes | The name of the limit the run reached, null when none. |
| `runs[].activity` | array | no | The latest events of the run, newest first. |
| `runs[].activity[].at` | string | no | When it happened. |
| `runs[].activity[].agent` | string | no | Who did it. |
| `runs[].activity[].text` | string | no | What happened, in one line. |
| `runs[].session_id` | string | yes | The id of the agent session. |
| `runs[].repo_dir` | string | yes | The directory the run works in. |
| `runs[].pr` | object | yes | The run's pull request, null before one exists. |
| `runs[].pr.number` | integer | yes | The number of the pull request. |
| `runs[].pr.url` | string | yes | The link to the pull request. |
| `runs[].ci_url` | string | yes | The link to the checks of the pull request. |
| `runs[].image` | string | yes | The container image the run built. |
| `runs[].smoke` | object | no | The smoke test results. |
| `runs[].smoke.dev` | object | yes | The result in the dev environment, null when not run. |
| `runs[].smoke.dev.result` | string | no | The result: passed, failed or not-run. |
| `runs[].smoke.dev.instance` | string | no | The instance tested, as component and environment. |
| `runs[].smoke.staging` | object | yes | The result in the staging environment, null when not run. |
| `runs[].smoke.staging.result` | string | no | The result: passed, failed or not-run. |
| `runs[].smoke.staging.instance` | string | no | The instance tested, as component and environment. |
| `runs[].smoke.staging.reason` | string | absent | Why the test failed or did not run. |
| `runs[].actor` | object | yes | Who started the run when an engine did, null otherwise. |
| `runs[].actor.type` | string | no | The type of actor; always engine. |
| `runs[].actor.name` | string | yes | The name of the engine. |
| `runs[].actor.id` | string | yes | The id the engine gave the run. |
| `runs[].engine` | string | yes | The name of the engine, null for other runs. |
| `runs[].issue` | object | yes | The issue the run serves, null when it serves none. |
| `runs[].issue.repo` | string | yes | The repository of the issue. |
| `runs[].issue.number` | integer | yes | The issue number. |
| `runs[].issue.url` | string | yes | The link to the issue. |
| `runs[].system` | string | yes | The system of an engine run. |
| `runs[].component` | string | yes | The component of an engine run. |
| `runs[].environment` | string | yes | The environment of an engine run. |
| `runs[].fix` | object | yes | The facts of an engine fix run, null for other runs. |
| `runs[].fix.route` | string | yes | The route the fix took. |
| `runs[].fix.criticality` | string | yes | The criticality of the issue. |
| `runs[].fix.change` | object | yes | The size of the change. |
| `runs[].fix.change.files` | integer | yes | The files changed. |
| `runs[].fix.change.lines` | integer | yes | The lines changed. |
| `runs[].fix.regression` | object | yes | The regression test of the fix. |
| `runs[].fix.regression.test` | string | yes | The test. |
| `runs[].fix.regression.before` | string | yes | Its result before the fix. |
| `runs[].fix.regression.after` | string | yes | Its result after the fix. |
| `runs[].fix.second_review` | object | yes | The second review of the fix. |
| `runs[].fix.second_review.result` | string | yes | The result of the review. |
| `runs[].fix.second_review.findings` | array | yes | What the review found. |
| `runs[].fix.second_review.findings[]` | string | no | One finding. |
| `runs[].fix.summary` | string | yes | The fix in a sentence. |
| `runs[].fix.policy` | object | yes | The policy that applied. |
| `runs[].fix.policy.level` | string | yes | The autonomy level. |
| `runs[].fix.decision` | object | yes | The decision about the change. |
| `runs[].fix.decision.action` | string | yes | What was decided, such as review or merge. |
| `runs[].fix.decision.outside` | array | yes | The limits of the policy the change exceeded. |
| `runs[].fix.decision.outside[]` | string | no | One limit. |
| `runs[].shape` | string | absent | The shape of the repository, when it is known. |

## `cplat dispatch claim`

Schema: 1

The claim: one item that the dispatcher hands to a remote slot, with everything the slot needs to build it. The command prints one claim, or `{"schema": 1, "claim": null, "reason": …}` when it hands nothing out; that answer is not a claim and has no table.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this document. |
| `claim_id` | string | no | The id of the claim: the unit, a dash and 8 lowercase hex characters. |
| `repo` | string | no | The repository, as owner and name. |
| `unit` | string | no | The name of the unit. |
| `item` | string | no | The issue or specification to build. |
| `kind` | string | no | The kind of work: fix or ship. |
| `mode` | string | no | How the work runs: single or team. |
| `spec` | string | yes | The specification id of a ship unit, null for a fix. |
| `branch` | string | no | The branch of the unit. |
| `base` | string | no | The branch a new unit branch starts from. |
| `approve` | string | yes | `self` when the slot approves the draft first, null otherwise. |
| `task` | string | no | The prompt the slot gives to `cplat headless`. |
| `budget` | object | no | The budget of the unit; the inner keys are not promised. |
| `loop_guard` | object | no | The limits that stop a looping unit. |
| `loop_guard.calls` | integer | no | The calls after which a loop stops the unit. |
| `loop_guard.minutes` | integer | no | The minutes after which a loop stops the unit. |
| `lease_expires_at` | string | no | When the lease runs out, as a time stamp with its UTC offset. |
| `resume` | boolean | no | True when the branch exists on GitHub and the slot goes on from it. |
| `resume_commit` | string | yes | The commit to go on from, null when `resume` is false. |
| `answer` | string | yes | The answers a person gave to the last stop of the item, null without. |
| `admission_value` | string | yes | The value the admission step attached; the slot gives it back in the outcome. |
| `issue` | object | yes | The text of the issue as it was frozen, null for a ship unit. |
| `issue.number` | integer | no | The issue number. |
| `issue.title` | string | no | The frozen title. |
| `issue.body` | string | no | The frozen body. |
| `issue.sha256` | string | no | The SHA-256 of the title, a line feed and the body, as 64 lowercase hex characters. |
| `run_id` | string | no | The run record of the unit on the dispatcher's machine. |

## `cplat dispatch build-claim`

Schema: 1

The outcome: what the slot reports back after it built a claim, with the usage it spent. The command writes it to a file for `cplat dispatch report-claim`.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this document. |
| `claim_id` | string | no | The id of the claim, copied from it. |
| `unit` | string | no | The name of the unit, copied from the claim. |
| `admission_value` | string | yes | The admission value, copied from the claim. |
| `outcome` | string | no | How the build ended: ready-to-land, done, escalated, unfinished or usage-limit. |
| `head_commit` | string | yes | The branch head the slot pushed last, null when it pushed nothing. |
| `pull_request` | string | yes | The link to the pull request, null when there is none. |
| `usage` | object | no | What the slot used. |
| `usage.tokens` | object | no | The tokens used, in total. |
| `usage.tokens.input` | integer | no | The input tokens. |
| `usage.tokens.output` | integer | no | The output tokens. |
| `usage.tokens.cache_read` | integer | no | The tokens read from the cache. |
| `usage.tokens.cache_write` | integer | no | The tokens written to the cache. |
| `usage.by_model` | object | no | The tokens by model name; the inner keys are not promised. |
| `usage.model` | string | yes | The model of the coordinator. |
| `usage.cost_usd` | number | yes | The cost in US dollars, null when the slot could not read all of it. |
| `usage.complete` | boolean | no | False when the slot could not read all usage. |
| `readings` | object | yes | The plan usage readings of the build, null when there are none. |
| `readings.five_hour` | array | no | The readings of the five hour window, oldest first. |
| `readings.five_hour[].at` | integer | no | When it was read, in seconds since the epoch. |
| `readings.five_hour[].used` | number | no | The share used, in percent. |
| `readings.five_hour[].resets_at` | integer | no | When the window resets, in seconds since the epoch. |
| `readings.seven_day` | array | no | The readings of the seven day window, oldest first. |
| `readings.seven_day[].at` | integer | no | When it was read, in seconds since the epoch. |
| `readings.seven_day[].used` | number | no | The share used, in percent. |
| `readings.seven_day[].resets_at` | integer | no | When the window resets, in seconds since the epoch. |
| `reset_at` | string | yes | When the usage limit resets, for usage-limit; null when unknown. |
| `escalation` | object | yes | Why the unit stopped for a person, for escalated; null otherwise. |
| `escalation.cause` | string | no | The cause class of the stop. |
| `escalation.reason` | string | no | The reason, in one line. |
| `run_record` | array | no | The run records of the slot; the items are not promised. |
| `ended_at` | string | no | When the build ended, as a time stamp with its UTC offset. |

## `cplat events`

Schema: 1

An event line: one thing that finished on this machine, as `cplat events` prints it, one JSON object per line. A session that waits reads these lines instead of polling.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this line. |
| `kind` | string | no | What finished, one of the kinds below; readers ignore kinds they do not know. |
| `position` | string | no | The position of this event; pass it to `--after` to read what follows it. |
| `list` | string | no | The id of the event list the event is in. |
| `seq` | integer | no | The number of the event in its list, from 1, consecutive. |
| `at` | string | no | When the event was written, as a UTC time stamp. |
| `repo` | string | yes | The repository as `owner/name`, null when the event has none. |
| `ref` | string | yes | The run id, claim id, pull request number or release tag, as a string; null for a drain. |
| `run_kind` | string | yes | The kind of the run for a run that ended (`dispatch` for a remote claim), else null. |
| `outcome` | string | no | How it ended, one of the outcomes of its kind below. |

The kinds and their outcomes:

- `run-ended`: `done`, `escalated`, `failed`, `abandoned`, `ready-to-land`, `unfinished`, `usage-limit` or `lost`
- `drained`: `done`
- `pr-merged`: `merged`
- `release-finished`: `done` or `failed`
- `benchmark-finished`: `done` or `failed`

A position is opaque: do not parse or compare it, keep the last one you saw and pass it back with `--after`. No line carries any other text: no reason of a run, title, log line or command.

A release may add event kinds without a new `schema` number; readers ignore kinds they do not know.

## `cplat events (control line)`

Schema: 1

The first line of every `cplat events` run, and a second one when the list is replaced while it follows. It says where the reading starts.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | The schema number of this line. |
| `kind` | string | no | `start` when the reading goes on from the position, `gap` when events may be missing. |
| `position` | string | no | Where the reading starts: events after it follow. It is opaque; pass it back with `--after`. |
| `reason` | string | absent | Why there is a gap, `expired` or `replaced`; only on a `gap` line. |

After a `gap` line the command prints the retained events and exits 3: the events between the position you passed and this one are lost.
