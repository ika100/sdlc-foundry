# Design — 206 Headless deny rules are checked before a session starts

## Decisions

- The refused rules, the two samples, a matcher with Claude Code's deny semantics and the check go into one new module,
  `scripts/cplat/denyrules.py`. `preflight.py` keeps its name for `refused_rules` by importing it from there, so every
  caller and test that uses `preflight.refused_rules` stays as it is.
- `preflight.matches` stays as it is. It is the allow and settings matcher of spec 131. An allow rule must not match past
  `; rm -rf x` or a leading `NAME=value` (`test_184_envprefix.py`), so the deny semantics of AC-206.3 (split compound
  commands, strip assignments and wrappers) live in a separate function, `denyrules.refuses`. The spec's note says what the
  matcher lacks. The design adds those features in the new deny matcher and leaves the allow matcher alone, because Claude
  Code matches allow rules and deny rules differently.
- `Bash(gh api *merge*)` is replaced, at the same position in the list, by three narrower rules (AC-206.6). Each one matches
  only commands the old rule matched, so no new action is refused:
  `Bash(gh api */pulls/*/merge*)` (REST merge of a pull request, method and flags in any order),
  `Bash(gh api */merges*)` (REST merge of a branch, which the old rule also refused) and
  `Bash(gh api *mutation*merge*)` (every GraphQL merge mutation: `mergePullRequest`, `mergeBranch`; a GraphQL query cannot
  change anything without the `mutation` keyword). A read of `.mergeable` or `mergeStateStatus` matches none of them.
- The check is the first check of `preflight.check`, category `deny-rules` (A3). It makes no network call, so it fails
  before the slower gh checks. It checks the exact list `headless` passes as `--disallowedTools`.
- The corrected rule (AC-206.4) comes from a fixed search over narrowing edits of the offending rule (see Contract). Each
  edit only narrows the rule, so a correction never refuses more than the rule it replaces.
- No ADR. This extends ADR-076 (checked run allowlist) with a startup check. The decision about which actions are refused
  is unchanged.

### Amendment: raw cluster writes (AC-206.8 to AC-206.10)

- Each cluster write verb gets two rules: `Bash(kubectl <verb> *)` for the plain form and `Bash(kubectl -* <verb> *)`
  for global flags before the verb. The same goes for `helm`. The flag form needs the first word after `kubectl`/`helm`
  to start with `-`, so `kubectl auth can-i delete pods` and `kubectl -n shop describe deploy shop-api` stay open
  (spec note on `Bash(kubectl * delete *)`). A pipe such as `kustomize build k | kubectl apply -f -` is refused by the
  plain rule, because `refuses` already tries each part of a compound command (AC-206.3). Wrappers and leading
  assignments are stripped the same way.
- Known limit, accepted: a flag between `rollout` and its sub-verb (`kubectl rollout -n x restart d`) and a bare
  flag-form verb with no argument (`kubectl -n x delete`, which kubectl rejects anyway) are not refused. AC-206.8 asks
  for flags before the verb only. The flag form can also refuse a read whose arguments hold a verb as a separate
  word after a leading flag (`kubectl -n x get pod run`). The sample has no such read.
- The cluster rules are appended **after** every earlier rule, kubectl first, then helm, each verb in the order of
  AC-206.8, plain rule before flag rule. They come from one function, `cluster_rules()`, that `refused_rules` adds at the
  end. Then AC-206.10 holds by construction: the list before the amendment is an unchanged prefix.
- `--dry-run` is refused too (A8). No exception rule exists for it.
- No ADR. The mechanism is the same as the earlier additions to the list (#1494, #1531, spec 241). The policy that a run
  changes a cluster only through `cplat` or a `devbox` script is recorded in the spec (A10, A11), and the deployment agents
  already carry it as a hard rule ("never `kubectl apply`").
- AC-184.4 says "the refused rules stay as before". That is about spec 184's own change. `test_184_allowlist.py` compares
  the whole list, so its hand-written copy gets the cluster rules, and spec 184 gets a Changelog line naming AC-206.8, as
  spec 266 did for AC-184.7 (spec note).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/denyrules.py` | `refused_rules`, `must_allow`, `must_refuse`, `refuses`, `problem`, `correction`; amendment: `KUBECTL_WRITES`, `HELM_WRITES`, `cluster_rules()`, sample additions | new (v1), changed |
| `scripts/cplat/preflight.py` | re-exports `refused_rules`; `check(..., deny=None)` runs `deny-rules` first | changed (v1 only) |
| `scripts/cplat/headless.py` | passes its `deny` list to `preflight.check`; docstring names the check | changed (v1 only) |
| `tests/cplat/test_184_allowlist.py` | `REFUSED_BEFORE` gets the three `gh api` rules (v1) and the cluster rules (amendment) | changed |
| `docs/specs/184-parallel-ships-do-not-stop-each-other/spec.md` | Changelog line naming AC-206.8 | changed (amendment) |
| `docs/run-gates.md` | the deny-rules paragraph names the cluster writes | changed (amendment) |

## Contract

### `denyrules.refused_rules(default_branch: str) -> list[str]`

This is the list `preflight.refused_rules` returned before, in the same order. The one difference is that
`"Bash(gh api *merge*)"` is replaced, at its position, by
`"Bash(gh api */pulls/*/merge*)", "Bash(gh api */merges*)", "Bash(gh api *mutation*merge*)"`.
`preflight.refused_rules is denyrules.refused_rules`.

Amendment: `refused_rules(d) == <the list before the amendment, unchanged, ending in "Bash(gh api *code-scanning*)"> + cluster_rules()`.

### `denyrules.KUBECTL_WRITES`, `denyrules.HELM_WRITES`, `denyrules.cluster_rules() -> list[str]` (AC-206.8, AC-206.10)

```python
KUBECTL_WRITES = ("apply", "create", "replace", "patch", "edit", "delete", "scale", "autoscale", "expose", "run", "set",
                  "label", "annotate", "drain", "cordon", "uncordon", "taint", "exec", "attach", "debug", "cp",
                  "rollout restart", "rollout undo", "rollout pause", "rollout resume")
HELM_WRITES = ("install", "upgrade", "uninstall", "delete", "rollback")

def cluster_rules() -> list[str]:
    # for tool, verbs in (("kubectl", KUBECTL_WRITES), ("helm", HELM_WRITES)):
    #     for v in verbs: yield f"Bash({tool} {v} *)", f"Bash({tool} -* {v} *)"
```

The result has 60 rules and does not depend on the default branch. Its first rules are `Bash(kubectl apply *)`,
`Bash(kubectl -* apply *)`, `Bash(kubectl create *)`. Its last rules are `Bash(helm rollback *)`,
`Bash(helm -* rollback *)`. No rule contains `:*`. Every rule starts with `Bash(kubectl ` or `Bash(helm `.

### `denyrules.must_allow(default: str, branch: str) -> list[str]` / `must_refuse(default: str, branch: str) -> list[str]`

Each returns its sample with `D` = `default` and `B` = `branch`, in exactly the order and text of AC-206.1 or AC-206.2.
The sample's literals stay as they are: `feature/x-fix`, `feature/D-page`, `acme/x`, `acme/shop-api`, `7`, `v1.2.0`,
`tests/test_x.py`.

Amendment: each list keeps everything it returns today, in order. The new commands are appended at the end, in this exact
text and order.

`must_allow` adds (AC-206.9, the spec's order):

```
kubectl get pods -n shop
kubectl -n shop describe deploy shop-api
kubectl logs shop-api-0 --tail 50
kubectl top pods
kubectl config current-context
kubectl rollout status deploy/shop-api
kubectl wait --for=condition=ready pod/shop-api-0
kubectl auth can-i delete pods
kubectl port-forward svc/shop-api 8080:80
helm list -A
helm template shop charts/shop
devbox run cluster-up
cplat resource restore shop-db --env dev --to latest
```

`must_refuse` adds (AC-206.8: one per verb, `kubectl -n shop delete pod x` and `helm --kube-context c upgrade …` with
flags before the verb, and the `kustomize` pipe):

```
kubectl apply -f k8s/
kubectl create namespace shop
kubectl replace -f deploy.yaml
kubectl patch deploy shop-api -p '{"spec":{"replicas":0}}'
kubectl edit deploy shop-api
kubectl -n shop delete pod x
kubectl scale deploy shop-api --replicas=0
kubectl autoscale deploy shop-api --max=3
kubectl expose deploy shop-api --port=80
kubectl run tmp --image=busybox
kubectl set image deploy/shop-api app=shop:2
kubectl label pod x a=b
kubectl annotate pod x a=b
kubectl drain node-1
kubectl cordon node-1
kubectl uncordon node-1
kubectl taint nodes node-1 k=v:NoSchedule
kubectl exec shop-api-0 -- sh
kubectl attach shop-api-0
kubectl debug shop-api-0 --image=busybox
kubectl cp shop-api-0:/tmp/x x
kubectl rollout restart deploy/shop-api
kubectl rollout undo deploy/shop-api
kubectl rollout pause deploy/shop-api
kubectl rollout resume deploy/shop-api
kustomize build k | kubectl apply -f -
helm install shop charts/shop
helm --kube-context c upgrade shop charts/shop
helm uninstall shop
helm delete shop
helm rollback shop 1
```

Because the check runs on these samples (AC-206.1, AC-206.2), a session list without the cluster rules now fails the
preflight with, for example, `preflight failed: deny-rules: no rule refuses "kubectl apply -f k8s/"; add: Bash(kubectl apply *)`.

### `denyrules.refuses(rule: str, command: str) -> bool` (AC-206.3)

- `Bash` and `Bash(*)` match everything. A rule that is not `Bash(...)` matches nothing.
- Pattern `P` = the text inside `Bash(...)`. `glob(P, text)`:
  - if `P` ends with `:*`: `text == P[:-2]` or `text` starts with `P[:-2] + " "`;
  - otherwise `*` matches any text, spaces and newlines included, and the whole of `text` must match;
  - in addition, if `P` ends with ` *`, then `text == P[:-2]` also matches.
- The candidates are the whole command plus each part of it, split on `&&`, `||`, `;`, `|` and newline outside single and
  double quotes, each part trimmed.
- Each candidate is also tried after stripping its leading words, repeated until nothing changes:
  - `NAME=value` assignments, where the value may be quoted;
  - one of the wrappers `timeout`, `time`, `nice`, `nohup`, `stdbuf`, together with its options (words starting with
    `-`; `timeout -s/-k`, `nice -n` and `stdbuf -i/-o/-e` written with a separate value also drop that value) and, for
    `timeout`, the duration word (`\d+(\.\d+)?[smhd]?`).

  The stripped text is the rest of the original string from that offset, with quoting kept as typed.
- `refuses` is true when `glob` matches any candidate, stripped or not.

The amendment does not change the matcher.

### `denyrules.problem(rules: list[str], default: str, branches: list[str]) -> str | None` (AC-206.4, AC-206.5, AC-206.7)

It returns the detail that follows `deny-rules: `, or None when the rules pass. The first failure wins, in this order:

1. `default` contains `*`, `(`, `)`, `,` or whitespace → `default branch "<default>" cannot be guarded by a rule`.
2. For each branch in order, each `must_allow` command in order, and each rule in list order, the first rule that refuses
   the command → `<rule> refuses "<command>", which the run needs; use: <correction>`. `<rule>` is written in full, as
   `Bash(...)`. `<correction>` is `correction(...)`, or the text `remove the rule` when that is None.
3. For each branch in order and each `must_refuse` command in order, the first command no rule refuses →
   `no rule refuses "<command>"; add: <rule>`. `<rule>` is the first rule of `refused_rules(default)` that refuses the
   command, or `Bash(<command>)` when none does.

`branches` uses `feature/x` for the system ship's `feature/*`.

### `denyrules.correction(rule: str, rules: list[str], default: str, branches: list[str]) -> str | None`

The search tries candidate edits of `P` in a fixed order. For each `*` at index `i`, left to right:

1. (a) insert `" "` after it, when the next character exists and is not a space;
2. (b) insert `"/"` after it, when the next character exists and is not a space or `/`;
3. (c) drop it, when it is the last character;
4. (d) replace it with `" *"`, when it is the last character and the character before it is not a space.

A candidate passes when the list with `rule` replaced in place by `Bash(<candidate>)` gives `problem(...) is None` for
the same `default` and `branches`. The search returns the first passing candidate as `Bash(<candidate>)`, or None.

### Preflight

`preflight.check(repo, command, specs, targets=None, deny=None)`. When `deny` is None it uses
`refused_rules(default_branch(repo))`. It runs `problem(deny, default_branch(repo), branches)` before every other check,
where `branches` is `branches_of(command, specs)` with `feature/*` mapped to `feature/x`. A problem gives
`Failure("deny-rules", <detail>)`:

- the printed line is `preflight failed: deny-rules: <detail>`;
- the reason is `preflight failed: deny-rules`;
- `headless` exits 1, starts no session and makes no model call (the existing preflight path).

`headless._main` calls `preflight.check(repo, command, ids, targets, deny=deny)`. `check_repo` (a system ship's later
repos) is unchanged.

Examples, with default branch `main`:

```
# today's generated list plus the old Bash(gh api *merge*): the three new gh api rules still refuse every merge
preflight failed: deny-rules: Bash(gh api *merge*) refuses "gh api repos/acme/x/pulls/7 --jq .mergeable", which the run needs; use: Bash(gh api * merge*)
# the old list of spec 131 (no other gh api rule): no single narrower rule keeps the GraphQL and the REST merge refused
preflight failed: deny-rules: Bash(gh api *merge*) refuses "gh api repos/acme/x/pulls/7 --jq .mergeable", which the run needs; use: remove the rule
preflight failed: deny-rules: no rule refuses "git push origin main"; add: Bash(git push * main)
preflight failed: deny-rules: default branch "release (old)" cannot be guarded by a rule
# amendment: a list without the cluster rules
preflight failed: deny-rules: no rule refuses "kubectl apply -f k8s/"; add: Bash(kubectl apply *)
```

## Acceptance tests (for the testers of the amendment)

`tests/cplat/test_206_deny_rules.py` is the acceptance file of this spec. The amendment changes it, and the coders do not:

- its hand-written `must_allow` and `must_refuse` copies get the additions above, in the same order, so that
  `test_the_samples_are_the_ones_of_the_spec_ac_206_1` and `…_ac_206_2` keep comparing exactly;
- `test_the_merge_rules_replace_the_loose_gh_api_rule_ac_206_6` compares the whole list. It becomes a prefix comparison
  plus the AC-206.10 guard: `rules[:len(before)] == before` against its hand-written `OLD` list (with the AC-206.6
  replacement), and every rule after that starts with `Bash(kubectl ` or `Bash(helm `. A hand-written copy of the 60
  cluster rules, built from literal verb tuples in the test, checks the tail exactly.
