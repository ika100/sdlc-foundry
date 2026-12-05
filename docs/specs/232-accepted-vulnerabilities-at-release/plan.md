---
spec_id: 232-accepted-vulnerabilities-at-release
shape: platform
spec_hash: 0afdb6e8c71e
summary: "A repo-owned .trivyignore.yaml read by both image scans, checked in CI and by cplat; release wait and the prod evidence name the accepted ids"
tasks:
  - id: t1
    title: "Templates: the seeded list, the check script and the ci.yml steps"
    files: [templates/service-python/.trivyignore.yaml, templates/service-python/scripts/accepted-cves.sh, templates/service-python/.github/workflows/ci.yml, templates/service-python/copier.yml, scripts/sync-template-copies.py]
    covers: [AC-232.1, AC-232.2, AC-232.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "cplat: accepted.py, release accepted, release wait --commit"
    files: [scripts/cplat/accepted.py, scripts/cplat/comprelease.py]
    covers: [AC-232.4, AC-232.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: "Release notes and prod evidence"
    files: [plugins/component/commands/release.md, scripts/cplat/evidence.py]
    covers: [AC-232.6, AC-232.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: "Docs, template guides, changelog fragment, plugin version"
    files: [docs/templates.md, docs/AGENTS.md, docs/changelog.d/1224-accepted-vulnerabilities.added.md, templates/service-python/CLAUDE.md]
    covers: [AC-232.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 232 Accepted vulnerabilities at release

The contract is [design.md](design.md). t1 applies to all six image templates (service-python is the source the copy
sync uses; the other five get the same files and ci.yml edits). Tests: `tests/cplat/test_232_accepted_cves.py`.
