# ADR-150: Domains are GitHub organizations, built when needed

**Status:** Accepted (2026-12-09)
**Builds on:** [ADR-053](053-domain-model.md) (the domain model), [ADR-028](028-unattended-delivery-without-branch-protection.md) (no branch protection), [ADR-060](060-a-cluster-repo-owns-shared-services.md) (the cluster repo)

## Context

ADR-053 took Backstage's system model without Domain and Group. Nothing groups systems above the System except a cluster repo, and the Owner in `system.yaml` is a required string that nothing on GitHub resolves (the domain model lists it as "not modelled"). The GitHub side of a system is set up repo by repo: each repo gets its own tokens (`SYSTEMS_TOKEN`, `SERVICE_REPOS_READ_TOKEN`, `ALERTS_TOKEN`, `PACKAGES_READ_TOKEN`) and the runner variable, fleet finds repos by owner and topic, and the org is read only when `system:new` decides where repos go.

The idea examined: let a GitHub organization stand for a domain, so that the platform can manage org-wide settings (secrets, rulesets, code scanning), map the Owner to a team and record system and component membership on the repos.

A test against a free organization (2026-12-09, one private and one public test repo, all removed afterwards) showed what the GitHub API allows:

| Capability | Private repo | Public repo |
|---|---|---|
| Create an organization | not possible on github.com (no API; browser only) | |
| Create repos, topics, repo settings | yes | yes |
| Teams: create, add members, grant repo rights | yes | yes |
| Custom properties: define, set on a repo, search by them | yes | yes |
| Repo secrets, environments, environment secrets | yes, delivered to workflows | yes |
| Org secrets and variables for selected repos | accepted by the API, **not delivered** to workflows | delivered |
| Org ruleset | refused: needs GitHub Team | refused |
| Repo ruleset | refused: needs Pro or a public repo | yes |
| Code scanning default setup, secret scanning | refused: needs Advanced Security | yes |
| Dependabot alerts, runner groups, runner tokens, app installations | yes | yes |

A GitHub App also can't be created through the API: its manifest flow needs one browser confirmation.

So on the free plan, used by the maintainer's own organizations, the org-wide settings that would justify the layer are refused for private repos, or accepted and silently ignored. Teams and custom properties work, but with one maintainer there are no teams to route to.

## Decision

1. **The model, when it is built:** a Domain is one GitHub organization and holds one or more systems. An Owner is a team in that organization. System and component membership is a pair of repo custom properties (`system`, `component`), which replaces the topic. A domain is created by a person in the browser; the platform configures it afterwards.
2. **Not built now.** The platform adds no domain noun, key or command until one of these holds: a second team or an organization with its own owners uses the platform, an adoption on GitHub Enterprise, or the maintainer's organizations move to a paid plan.
3. **What pays off now is built without domains:** a GitHub App for CI and the dispatcher in place of the personal tokens (#1366), and a check that reports a secret that is set but never reaches CI (#1367). Both work per repo or per owner and carry over unchanged if domains come.

## Consequences

- No new noun in the docs, `system.yaml`, the console or the checks; the Owner stays a string.
- A later domain spec starts from this model and the test table above, and must re-run the test, because plan features change.
- Any check of org-wide settings must tell "not available on this plan" apart from a gap with a fix, and must test that a secret is delivered, not only that it exists.
- The 6.0 layout (every component in one system, one system per repo, the cluster repo; [ADR-160](160-every-component-belongs-to-one-system.md)) is what the Domain builds on, and the Domain can arrive in a minor release.
- Branch protection stays optional (ADR-028): on the free plan a guard on `main` exists only for public repos.
