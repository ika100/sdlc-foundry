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

## System repo

Home: site/src/content/docs/concepts/shapes.md
A system repo is the repository that holds one system: its `system.yaml` and the manifests that the renderer generates from it. Its shape is `system`, and a repo holds one system.
