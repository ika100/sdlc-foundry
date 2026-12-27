# Glossary

This page is for anyone who meets a platform term and wants its plain meaning. Each entry is one or two sentences, and the home page of the term tells you more.

## System

Home: site/src/content/docs/concepts/domain-model.md
A system is what you deliver as one: all its components, resources and environments. It has one file, `system.yaml`.

## Component

Home: site/src/content/docs/concepts/domain-model.md
A component is something you build, in its own repository. It is a service, a website or a library.

## API

Home: site/src/content/docs/concepts/domain-model.md
An API is what a component offers to others, and who uses it. The contract between components is part of it.

## Resource

Home: site/src/content/docs/concepts/addons.md
A resource is something a component uses but you do not build, such as a database. It has a name and a type.

## Resource instance

Home: site/src/content/docs/concepts/addons.md
A resource instance is one resource in one environment. The staging database is an example.

## Cluster

Home: site/src/content/docs/concepts/domain-model.md
A cluster is the place systems run. It holds the operators and the secret store that several systems share.

## Environment

Home: site/src/content/docs/concepts/environments.md
An environment is a stage a system passes through, such as staging or prod. Each stage has its own rules for getting in.

## Instance

Home: site/src/content/docs/concepts/domain-model.md
An instance is one component running in one environment at one version.

## Spec

Home: site/src/content/docs/concepts/domain-model.md
A spec says what should change in a system or a component. It has numbered criteria that tests check.

## System spec

Home: site/src/content/docs/concepts/domain-model.md
A system spec describes a change to a whole system. A plan splits it into one spec for each component.

## Shape

Home: site/src/content/docs/concepts/shapes.md
A shape is a kind of repository. It decides the template and the agents that a component gets.

## Coordinator

Home: docs/AGENTS.md
The coordinator is the Claude Code session that runs a command such as `/component:ship`. It calls `cplat` for every step that is code and hands the judgement work to agents.

## Headless run

Home: docs/unattended-delivery.md
A headless run is a command that `cplat headless` runs without an open Claude Code window. It resumes in fresh sessions until the work is done or escalated.

## Escalation

Home: docs/unattended-delivery.md
An escalation is a run stopping to ask you, because a rule needs a person. Examples are a changed acceptance test that no review accepts, red CI after three fix rounds, or a decision the spec does not answer. You see it in `cplat needs` and through the notifications you chose ([notifications](notifications.md)).

## Run record

Home: docs/unattended-delivery.md
A run record is one JSON record per run in a private GitHub repo: phases with durations, CI rounds, escalations, tokens and cost, never secrets or file contents. `cplat platform runs report` reads them.

## Run tree

Home: docs/unattended-delivery.md
A run tree is the outermost run together with every ship, build and CI wait it starts below it. One budget covers the whole tree.

## Budget

Home: docs/unattended-delivery.md
A budget caps a run tree in wall-clock minutes, agent invocations, CI reruns and estimated cost, by default 180 minutes, 60 invocations, 6 reruns and USD 15 per ship. A run that reaches a limit starts nothing new and escalates, and it can resume with a higher limit.

## Red tests

Home: docs/HOW-IT-WORKS.md
Red tests are the failing acceptance tests a build writes first, one per criterion, before any code. Once they fail for the missing behaviour they are locked, and agents may not weaken them.

## Smoke test

Home: docs/unattended-delivery.md
A smoke test is a short check from the spec's `(smoke)` criteria that runs against a deployed instance. A green smoke in dev moves the version on to staging, and a red one files a `smoke-failure` issue.

## System ship

Home: docs/HOW-IT-WORKS.md
A system ship, `/system:ship`, delivers a system spec across its repositories. Each repository builds its part in the order of the plan, in parallel where the plan allows.

## Dispatcher

Home: docs/dispatch.md
The dispatcher, `cplat dispatch`, reads a policy file and starts the fix runs of triaged issues and the ship runs of approved specs for you, in parallel slots. It is plain code and calls a model only for a few checks.

## Unit

Home: docs/dispatch.md
A unit is one run that the dispatcher starts: the fix of one issue or the ship of one spec, each in its own git worktree. A unit that escalates gets the label `needs-decision`.

## Engine

Home: docs/autonomy.md
An engine is an always-on program that fixes a running system without waiting for a person, within the autonomy you declare per environment in `system.yaml`. It never promotes a version forward.

## Retro

Home: docs/unattended-delivery.md
The retro is a weekly issue built from the run records, comparing the last complete week with the one before. It proposes the next specs, each checked against that evidence.

## Journey

Home: docs/PERFORMANCE.md
A journey is the platform's recorded end-to-end run: from an empty folder to an API, Postgres and a web UI in prod, driven by the same sentences each time. The performance record measures every journey the same way.

## System repo

Home: site/src/content/docs/concepts/shapes.md
A system repo is the repository that holds one system: its `system.yaml` and the manifests that the renderer generates from it. Its shape is `system`, and a repo holds one system.
