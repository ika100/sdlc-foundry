# Verification — 206 Headless deny rules are checked before a session starts

**Result:** pass
**Commit:** f4a03ad8 · **Base:** d03501d3 · **Trace:** 10/10 criteria named by tests

This verification covers the amendment of 2026-12-28 (AC-206.8 to AC-206.10) and checks again that AC-206.1 to AC-206.7 hold with the longer list and samples. The diff from the base also holds main's merged changes (spec 285 taint: `headless.py`, `hooks.json`, `taint*.py`; #1765, #1787, #1812, #1813, #1814, #1817). Those are not part of this spec and are not judged here.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-206.1 | met | `tests/cplat/test_206_deny_rules.py::test_the_samples_are_the_ones_of_the_spec_ac_206_1`, `::test_no_generated_rule_refuses_a_command_the_run_needs_ac_206_7`, `::test_a_rule_that_refuses_a_needed_command_stops_the_run_ac_206_4` (component ship and `/system:ship`) | `scripts/cplat/denyrules.py:47-61`, `scripts/cplat/preflight.py:358-359`, `scripts/cplat/headless.py:668` | The sample is compared in full against a hand-written copy and now ends with the 13 commands of AC-206.9. It also holds the #1494 `git mv`/`mkdir` commands from earlier changes, a superset already accepted in v1. |
| AC-206.2 | met | `::test_the_must_refuse_sample_is_the_one_of_the_spec_ac_206_2`, `::test_every_command_the_run_must_not_run_is_refused_ac_206_7`, `::test_a_missing_refusal_stops_the_run_ac_206_5` | `scripts/cplat/denyrules.py:64-88`, `:220-224` | The sample now ends with the 31 cluster-write commands of the design. |
| AC-206.3 | met | `::test_a_rule_matches_a_command_as_claude_code_does_ac_206_3` (26 cases), `::test_each_cluster_write_verb_is_refused_as_part_of_a_compound_command_ac_206_8` (`&&`, assignment, `timeout` on every cluster verb) | `scripts/cplat/denyrules.py:100-181` | The matcher is unchanged by the amendment. The only addition is the alias `candidates = _candidates` (`:172`) from spec 285, which does not change behaviour. |
| AC-206.4 | met | `::test_the_old_gh_api_rule_is_named_with_its_correction_ac_206_4`, `::test_where_no_single_rule_is_right_the_line_says_remove_the_rule_ac_206_4`, `::test_a_rule_that_refuses_a_needed_command_stops_the_run_ac_206_4`, `::test_the_correction_passes_the_whole_sample_ac_206_4`, `::test_a_rule_without_a_correction_gives_none_ac_206_4`, `::test_the_deny_check_runs_before_the_other_preflight_checks_ac_206_4` | `scripts/cplat/denyrules.py:186-219`, `scripts/cplat/preflight.py:358-359` | Each test asserts the exact line, exit 1, no session, 0 invocations and 0 cost, and the reason `preflight failed: deny-rules`. The correction search now runs over the longer list and still gives `Bash(gh api * merge*)`. |
| AC-206.5 | met | `::test_a_missing_refusal_stops_the_run_ac_206_5`, `::test_a_missing_refusal_with_no_generated_rule_adds_the_command_itself_ac_206_5`, `::test_a_default_branch_a_rule_cannot_guard_stops_the_run_ac_206_5` (`*`, `(`, `)`, `,`, space, tab), `::test_the_unguardable_default_branch_wins_over_every_other_finding_ac_206_5` | `scripts/cplat/denyrules.py:212-213`, `:220-224` | |
| AC-206.6 | met | `::test_the_merge_rules_replace_the_loose_gh_api_rule_ac_206_6`, `::test_a_read_of_the_merge_state_is_not_refused_ac_206_6`, `::test_every_merge_command_is_still_refused_ac_206_6`, `tests/cplat/test_184_allowlist.py::test_the_refused_rules_stay_as_before_and_match_none_of_the_new_rules_ac_184_4` | `scripts/cplat/denyrules.py:34` | The whole-list test is now a prefix comparison plus an exact check of the 60-rule tail, as the design says. |
| AC-206.7 | met | `::test_no_generated_rule_refuses_a_command_the_run_needs_ac_206_7`, `::test_every_command_the_run_must_not_run_is_refused_ac_206_7` (4 defaults x 2 ship branches), `::test_the_whole_check_passes_for_the_generated_rules_ac_206_7`, `::test_an_over_matching_rule_fails_with_its_name_and_the_command_ac_206_7`, `::test_an_under_matching_set_fails_with_the_command_ac_206_7` | `scripts/cplat/denyrules.py:211-225` | The assertion messages name the rule and the command. They now also cover the cluster samples. |
| AC-206.8 | met | `::test_each_cluster_write_verb_is_refused_plain_ac_206_8`, `::test_each_cluster_write_verb_is_refused_with_flags_before_it_ac_206_8`, `::test_each_cluster_write_verb_is_refused_as_part_of_a_compound_command_ac_206_8` (with the `kustomize` pipe), `::test_the_samples_hold_a_command_for_each_cluster_verb_ac_206_8`, `::test_the_cluster_rules_are_sixty_and_independent_of_the_default_branch_ac_206_8`, `::test_the_must_refuse_sample_is_the_one_of_the_spec_ac_206_2`, `test_184_allowlist.py` (`CLUSTER`) | `scripts/cplat/denyrules.py:11-24`, `:44`, `:76-88` | All 25 kubectl verbs and 5 helm verbs come from hand-written tuples in the test, not imported. The tests cover each verb plain, with `-n shop`/`--kube-context c` before the verb, after `&&`, after `FOO=1` and after `timeout 30`, for all 4 defaults. A regex finds one sample command per verb, and both flag-first commands and the pipe are in the sample. |
| AC-206.9 | met | `::test_cluster_reads_and_platform_commands_are_not_refused_ac_206_9` (13 commands x 4 defaults), `::test_the_samples_are_the_ones_of_the_spec_ac_206_1`, `::test_no_generated_rule_refuses_a_command_the_run_needs_ac_206_7` | `scripts/cplat/denyrules.py:23` (the flag rule needs `-` right after the tool, so `kubectl auth can-i delete pods` stays open), `:57-61` | |
| AC-206.10 | met | `::test_the_cluster_rules_leave_the_earlier_rules_untouched_ac_206_10`, `::test_the_merge_rules_replace_the_loose_gh_api_rule_ac_206_6`, `test_184_allowlist.py::test_the_refused_rules_stay_as_before_and_match_none_of_the_new_rules_ac_184_4` (`== REFUSED_BEFORE + CLUSTER`) | `scripts/cplat/denyrules.py:29-44` | Two hand-written lists confirm that the earlier list is an unchanged prefix and that only `Bash(kubectl `/`Bash(helm ` rules follow it. |

## Non-goals

None of the non-goals is implemented:
- Force pushes are still refused (`--force-with-lease` is in the must-refuse sample).
- No check of the user's settings layers was added, and `git -C`/`sh -c` pushes are still not guarded.
- No other refused action changed: the AC-206.10 test shows the earlier rules are an unchanged prefix.
- No template permission rules changed: the diff touches no `templates/` file.
- No rule covers `kubectl config use-context` or `helm repo add`. The plain rules name only write verbs, and the flag rules need a leading `-`.
- No rule covers `argocd`, `flux` or `k3d`.
- No layout owned by a template changed.

## Deviations from the plan

- `tests/cplat/test_206_deny_rules.py` is in no task's `files`. Acceptable: plan.md says the testers own the acceptance file (commits `9d4529f8`, `1fb9006f`, `d1968df1`).
- `docs/run-gates.md` (t2) also shortens wording in unrelated paragraphs to stay within the page word limit (commit `678b7f56`). It drops the sentences "The run stops before any session." and "The checks run in this order: …". Acceptable: the file is in t2. The paragraph before the section still says the preflight runs before the first session. The category table still lists the checks, though their order is no longer stated, which is a small loss for readers.
- t1 and t2 are `done: true`. The contract matches design.md: `KUBECTL_WRITES`, `HELM_WRITES`, `cluster_rules()` (60 rules, plain rule before flag rule, kubectl before helm), `refused_rules(d) == before + cluster_rules()`, and the sample additions in the exact text and order. The matcher, `problem` and `correction` are unchanged. Spec 184 has the Changelog line naming AC-206.8.

## Contract

Matches `design.md`, "Amendment" and Contract. The changelog fragment `docs/changelog.d/1769-unattended-runs-refuse-raw-cluster-writes.changed.md` follows the plan's form.

## Mutation check (report only)

1 of 1 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
