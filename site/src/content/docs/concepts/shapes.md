---
title: "Shapes"
description: "A shape is a kind of repository; it decides the template and the agents."
sidebar:
  order: 2
---

Every repository has a **shape**, one of <!-- generated: shapes -->`service-python`, `library-python`, `web-nextjs`, `gitops-app`, `cluster-gitops`, `service-java`, `service-go`, `service-typescript`, `library-typescript`, `service-dotnet`, `library-dotnet` and `library-java`<!-- /generated: shapes --> (the repository of a cluster, see the [cluster guide](/sdlc-foundry/guides/clusters/)). In the [domain model](/sdlc-foundry/concepts/domain-model/) a shape is a component's `type` and `lang` in `system.yaml` (`service` + `java` is `service-java`, `service` + `typescript` is `service-typescript`, `service` + `csharp` is `service-dotnet`, `website` + `typescript` is `web-nextjs`, `library` + `typescript` is `library-typescript`, `library` + `csharp` is `library-dotnet`); `gitops-app` is the repository of the system itself. The shapes of this version:

<!-- generated: shapes -->
| Shape | What it is | Deployable | Status |
|---|---|---|---|
| `service-python` | python / fastapi | yes | stable |
| `library-python` | python | no | stable |
| `web-nextjs` | typescript / nextjs-app-router | yes | stable |
| `gitops-app` | gitops | no | stable |
| `cluster-gitops` | gitops | no | stable |
| `service-java` | java / spring-boot-3 | yes | stable |
| `service-go` | go | yes | stable |
| `service-typescript` | typescript / fastify | yes | stable |
| `library-typescript` | typescript | no | stable |
| `service-dotnet` | csharp / aspnetcore-minimal-api | yes | stable |
| `library-dotnet` | csharp | no | stable |
| `library-java` | java | no | stable |
<!-- /generated: shapes -->

The shape decides:

- which **template** creates the repository (CI, Dockerfile, `devbox` recipes, agent instructions),
- which **agents** work on it (a Java coder knows Maven and Spring; a web tester knows Vitest and Playwright; the `svc-ts` agents know Fastify and Drizzle; the `svc-dotnet` agents know ASP.NET Core and EF Core),
- the **runtime defaults** the GitOps repository uses when it composes the service: port, probes, user, writable volumes, CPU and memory settings, metrics path.

The orchestration commands (`/component:spec`, `/component:plan`, `/component:build` and friends) are the same for every shape; the shape is detected from the repository and the right agents are routed in. All shapes share the same `devbox run` recipes, so humans, CI and agents behave identically.

The registry is `shapes.yml`, the single source of truth, validated by `scripts/shapes.py check`. See the generated [shapes table](/sdlc-foundry/reference/shapes/) and [how to add one](/sdlc-foundry/guides/add-a-shape/).
