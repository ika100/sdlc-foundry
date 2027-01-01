---
title: "What is an AI SDLC?"
description: "An AI SDLC is a software development lifecycle in which AI agents do the routine work of each stage and people make the decisions. The stages, the controls and how to start."
sidebar:
  order: 1.5
---

This page is for team leads and engineers who want to know what an AI SDLC is. It explains the stages, the controls that make agents safe to use, and how to start.

## The short answer

An **AI SDLC** is a software development lifecycle (SDLC) in which AI agents do the routine work of each stage and people make the decisions. The stages stay the same: plan, design, build, test, review, release and operate. What changes is who does the work, and what proves that it is right.

You will also read **AI-native SDLC** and **agentic SDLC**. People use the three names loosely for the same idea. "Agentic" stresses that the agents run several steps on their own. "AI-native" stresses that the process was designed for agents, not patched afterwards.

## How it differs from a coding assistant

A coding assistant speeds up one stage: writing code. The other stages keep their pace, so the work waits there instead. More code arrives at the same review queue, the same test suite and the same deploy process.

An AI SDLC covers the whole way, from the request to the running software. It also needs a way back, so that a failure in production becomes the next piece of work.

## The stages

| Stage | What agents do | What a person decides |
|---|---|---|
| Plan | Ask questions, write the spec with acceptance criteria | Is this what we want? |
| Design | Propose the design, split it into tasks | The trade-offs the spec leaves open |
| Build | Write the code, task by task | Nothing, unless an agent is stuck |
| Test | Write tests from the criteria, run them | Nothing, if the criteria were right |
| Review | Check the change against each criterion | Which changes need human eyes |
| Release | Open the pull requests, deploy to the first environment | When it goes to production |
| Operate | Turn alerts and failures into issues | What to fix first |

## The controls that make it safe

Agents make mistakes, and they sound sure when they do. An AI SDLC therefore rests on checks that an agent cannot talk its way past:

- **A [spec](/sdlc-foundry/reference/glossary/#spec) that a person approves.** It says what "done" means before any code exists. This is called spec-driven development.
- **Tests that come first and stay locked.** Otherwise an agent can get a green build by weakening the test.
- **Gates that are code, not prompts.** Merging, deploying and promoting should follow tested rules, not a model's judgement.
- **Small, reviewable changes.** Every step leaves a pull request that you can read and revert.
- **Limits per [environment](/sdlc-foundry/reference/glossary/#environment).** Agents may do more in dev than in production.
- **Measurements.** Record time, cost and defects per run, or you cannot tell whether it helps.

## How sdlc-foundry does it

sdlc-foundry is an open-source AI SDLC platform for Claude Code, GitHub and Kubernetes. You decide at three points:

1. **Route an issue.** You choose what is worth doing.
2. **Approve its spec.** Agents ask you questions and write it with acceptance criteria.
3. **Promote to production.** Promotion is a pull request that you review.

Between those points, agents plan, write failing tests, code and review. A tested command-line tool runs the gates, merges on green CI and waits until the change runs in dev. GitOps deploys it, and a firing alert can come back as an issue. [How it works](/sdlc-foundry/guides/how-it-works/) shows each step.

The results are public. [Proof: measured runs](/sdlc-foundry/proof/) lists the time, cost and defects of each recorded run.

## When you do not need one

If you only change code in one existing repository, a coding agent alone may be enough. In our own tests, Claude Code without the platform did that equally well for about a quarter of the cost. [Foundry or plain Claude](/sdlc-foundry/reference/foundry-vs-plain/) has the numbers.

A full AI SDLC pays off when you also create services, run them and have to keep them consistent.

## How to start

1. **Pick one small service**, not your most important one.
2. **Write acceptance criteria first**, and have a person approve them.
3. **Automate the checks before you automate the merge.** Agents need a CI that you trust.
4. **Let agents deploy to dev only.** Keep production behind a person.
5. **Measure a few runs**, then decide what to hand over next.

To try this with sdlc-foundry, follow the [quickstart](/sdlc-foundry/get-started/). To see how it relates to other tools, read the [comparison](/sdlc-foundry/compare/).
