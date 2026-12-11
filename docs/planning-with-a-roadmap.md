# Planning with a roadmap

This page is for the person who owns a repo's goals. A roadmap is one file you write that groups the goals into Now, Next and Later, and the platform shows how far each goal is.

## The file

The roadmap is `docs/roadmap.md` at the root of the repo. It has four sections, in any order: `## Now`, `## Next`, `## Later` and `## Done`. Each goal is one line, `- **<item-id>**: <goal>`, with a short name and the goal in your words. The name is kebab-case: lowercase letters, digits and hyphens, starting with a letter.

<!-- sample: illustration -->
```markdown
## Now
- **offline-mode**: tasks can be edited without a connection
  Open: invite by e-mail or by link
## Next
- **reminders**: an e-mail the morning a task is due
## Later
- **shared-boards**: several users work on one board
## Done
- **postgres-storage**: tasks survive restarts
```

An indented line below a goal either continues the goal or, when it starts with `Open:`, records a question that is still open. Every other heading ends the section, and text outside the four sections is ignored. A name used twice, a name that is not kebab-case and a list line that is not a goal are errors, and `cplat spec check` reports them.

## Where a roadmap lives

The gitops repo of a [system](GLOSSARY.md#system) has one by default: it holds the goals of the whole product. Any other repo with goals of its own can have one too, such as a library or the platform repo. A [component](GLOSSARY.md#component) of one system has none, because the roadmap of the system covers its work.

No template creates the file. Start it when you have goals to order.

## Who changes it

You decide what is Now, Next or Later. An agent edits the file only when you say so, and only in a pull request that you merge. Nothing generates the roadmap, and nothing moves a line on its own: when every [spec](GLOSSARY.md#spec) of a goal is released, the view says `all specs released: move the line to ## Done`, and you do it.

## Tying specs to a goal

A spec names its goal with an optional front-matter line:

<!-- sample: illustration -->
```yaml
roadmap: offline-mode
```

Create it with `cplat spec new "Offline banner" --roadmap offline-mode`, or add the line to the front matter by hand. A name that is not in the file is an error in `cplat spec check`. The field is not part of the approved text, so changing it needs no amendment. Component specs that a system plan creates carry none.

## The view

`cplat roadmap` prints each section with its goals, and under each goal its specs, their state and how many are merged. The states are `draft`, `approved`, `building`, `done, not merged`, `merged` and `released in <tag>`. `cplat roadmap --json` prints the same as one document. It writes nothing and needs no network.

Specs that name a goal the file does not have are listed apart. In a gitops repo, a last line `next:` names the [system spec](GLOSSARY.md#system-spec) to plan or ship next and the command for it. `cplat next` lists that spec first and tags it with its goal.

Without a roadmap file, `cplat roadmap` says so and prints the lines to start one.

## The order of work

The dispatcher takes the ready work in this order: items you pinned, then `label:p0`, then `label:bug`, then specs of Now goals, then specs of Next goals, then the rest. Inside each group `label:p1`, the spec number and the age decide. So the default priority is `[label:p0, label:bug, roadmap, label:p1, spec-order, oldest]` as soon as `docs/roadmap.md` is on the main branch. Without the file nothing changes.

If your policy file has its own `priority` list, it uses the roadmap only where the list names `roadmap`. Otherwise `cplat dispatch plan` prints a note that the roadmap is not used. See [the dispatcher](dispatch.md).

## Slicing a goal

A goal is usually larger than one spec. Slice it into specs that each ship alone and leave the product working. Put the visible entry point last: the menu entry, the route or the command that lets a user reach the new behaviour. Until that last spec ships, the earlier ones are in the release but nobody sees them. A release can then leave at any time, and no flag is needed to hide half-done work.

## Background

The roadmap was specified in spec 245. The file is read by `scripts/cplat/roadmap.py`.
