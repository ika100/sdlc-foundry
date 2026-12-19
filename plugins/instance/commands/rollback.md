---
description: "Roll one or more components of one environment back to the version it ran before; one PR, prod needs an explicit yes. Usage: /instance:rollback <component...> --env <env> [--to <version>] --reason \"<text>\""
---

Run in the gitops-app repo. **Request:** $ARGUMENTS

A rule marked **Hard rule:** is never departed from. Any other rule is a practice: where its stated purpose does not apply, depart from it and name each departure and its reason in one line of your report.

One `cplat` call per Bash invocation, from the repo root; read its output whole, never through `grep`, `head` or `tail`, because its last lines carry the decisions and fixes. Errors carry a `fix:` line.

1. **Preview** with `cplat instance rollback <ARGS> --dry-run` and show it verbatim, because the person decides on it.
2. **Reason.** Staging and prod need `--reason` of three words or more, because the PR is the record of why. The person gives it; an unattended run takes it from the incident it acts on.
3. **Production gate.** For `--env prod` print `ABOUT TO ROLL BACK PRODUCTION` with the components and versions and repeat each `WARNING:` line. **Hard rule:** pass `--confirm prod` only after the user's explicit yes, because a prod rollback changes what the users run.
4. **Run** the same command without `--dry-run`. It opens the PR and never merges it; report its output.
5. **Wait** after the merge as `/instance:promote` step 5 says: `cplat system wait --env <env> --refresh`, handling `RED:` and `TIMEOUT:` there.

On `RED:`, `NO RUN:`, `ESCALATED:` or an unknown exit code, start one `shared:diagnose` agent as `/instance:promote` says, because a `false alarm` never passes a gate that `cplat` refused.
