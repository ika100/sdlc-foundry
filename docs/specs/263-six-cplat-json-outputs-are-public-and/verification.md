# Verification — 263 Six cplat JSON outputs are public and stable

**Result:** pass
**Commit:** fd1e825c · **Base:** 9524cb8f · **Trace:** 6/6 criteria named by tests (`tests/cplat/test_263_json_outputs_acceptance.py`)

Only spec 263's changes are judged. The diff also carries commits of specs 262 and 267 (`doctor.py`, `unattended.py`, `dispatch_pace.py`, `mutation.py`, `build.md`, ...). This is the third review, covering two fix rounds:
- `ef4bc12d..3cbc13ef`: three page rows, the `next-roadmap` fixture, and ADR-165 filled in.
- `3cbc13ef..fd1e825c`: `needs` writes `cause` only when it is set, plus a fixture for an escalated run without an escalation.

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-263.1 | met | `test_263_json_outputs_acceptance.py::test_page_names_exactly_the_six_outputs`, `::test_page_names_a_schema_number_of_one_for_each_output`, `::test_every_page_row_has_type_null_and_meaning`, `::test_page_lists_nested_fields_to_the_depth_a_consumer_reads`, `::test_plan_origin_is_listed_for_dispatch_status_and_plan`; `test_json_outputs_contract.py::test_every_output_conforms_to_the_page_and_every_row_is_reached` | `docs/JSON-OUTPUTS.md:18-480`, `scripts/cplat/needs.py:301-303`, `scripts/cplat/nextcmd.py:260-261` | The page names the six outputs with `Schema: 1`. Every row has a type, a Null value and a one-line meaning. The fields the producers print are listed, with opaque rows where design.md allows them. `items[].cause` is `absent`, and `needs.py:303` now writes the key only when the value is not null. That matches the page's definition of `absent` (`docs/JSON-OUTPUTS.md:14`). The new fixture (`support_json_outputs.py`, run `006-bare`) runs the escalated-without-escalation path through the check. |
| AC-263.2 | met | `::test_page_states_other_json_outputs_are_internal`, `::test_page_states_fields_may_be_added_and_consumers_ignore_unknown_ones`, `::test_page_states_breaking_changes_raise_schema_and_get_a_changelog_entry`, `::test_page_states_one_schema_per_release_so_consumers_pin` | `docs/JSON-OUTPUTS.md:5-16` | The four rules match the criterion's wording. The tests look for keywords inside `## Rules`, which is enough against the text as written. |
| AC-263.3 | met | `::test_a_missing_field_fails_naming_output_and_field`, `::test_a_field_of_another_type_fails_naming_output_and_field`, `::test_a_different_schema_number_fails_naming_the_output`, `::test_null_passes_where_the_page_allows_it_and_fails_where_it_does_not`, `::test_a_conforming_document_has_no_problem_and_extra_fields_are_ignored`, `::test_nested_fields_are_checked_through_objects_and_list_items`, `::test_a_bool_is_neither_an_integer_nor_a_number`; `test_json_outputs_contract.py::test_every_output_conforms_to_the_page_and_every_row_is_reached` | `scripts/cplat/json_outputs.py:169-190`, `tests/cplat/support_json_outputs.py` (`documents`) | The problem lines name the output and the path. A schema that is not an int counts as a mismatch. Null passes for `yes`, and extra keys never fail. The fixture documents come from the real producers. |
| AC-263.4 | met | `::test_a_field_removed_from_the_page_fails_without_a_higher_schema`, `::test_a_type_change_fails_without_a_higher_schema`, `::test_a_higher_schema_allows_removal_and_type_change`, `::test_a_lower_schema_does_not_count_as_raised`, `::test_latest_release_is_the_newest_v_tag_reachable_and_none_without_one`, `::test_page_at_returns_the_page_text_at_a_ref_or_none`; `test_json_outputs_contract.py::test_the_page_keeps_the_fields_of_the_latest_release_or_raises_the_schema` | `scripts/cplat/json_outputs.py:203-240` | A field still on the page but gone from the output is caught by `check_output`, whatever the schema number. |
| AC-263.5 | met | `::test_a_raised_schema_without_a_fragment_is_a_problem`, `::test_a_raised_schema_with_a_fragment_naming_output_and_number_passes`, `::test_a_fragment_for_another_output_or_number_does_not_count`, `::test_each_raised_output_needs_its_own_fragment`, `::test_house_rule_fails_a_raised_schema_without_a_fragment_and_passes_with_one`, `::test_house_rule_json_schema_is_registered` | `scripts/cplat/json_outputs.py:242-273`, `scripts/cplat/house_rules.py:35-36,149-150` | Design departure: any unreleased fragment counts, not only one from this pull request. It is recorded in design.md and acceptable. |
| AC-263.6 | met | `::test_guard_the_producers_of_the_six_outputs_keep_schema_one`, `::test_guard_the_plan_usage_source_stays_in_the_plan_document`; `test_json_outputs_contract.py::test_every_output_conforms_to_the_page_and_every_row_is_reached` | `scripts/cplat/dispatch_pace.py` (`doc`: `origin`), `scripts/cplat/needs.py:303`, `tests/cplat/support_json_outputs.py` (`documents`, schema assert) | Every document carries `"schema": 1`, and `plan.origin` is reached non-null in status and plan. All listed fields are guarded by the coverage check. The one producer change keeps `cause` with the same value and meaning whenever a cause exists. Only a null `cause` on an escalated run without an escalation dict becomes a missing key, and a reader using `get("cause")` sees the same result. Acceptable. |

## Non-goals

No event stream, server or API, and no flag for older schemas. `cplat platform runs report --json` stays off the page. No text output or exit code changed. The site gains one reference sidebar entry (`site/astro.config.mjs`), which the plan asks for. Header, footer and navigation layout are unchanged. ✔

## Deviations from the plan

- `tests/cplat/test_plugins_114.py` is in no task's `files`. It exempts the page heading `## \`cplat runs --json\`` that the frozen acceptance test pins from the 4.x name scan. Acceptable: narrow, a single line, and test-diff clean.
- `docs/adr/165-public-json-outputs.md` and `docs/adr/README.md` are in no task's `files`, because the orchestrator created them as design.md says. Acceptable; Context and Consequences are filled.
- `scripts/cplat/needs.py` is in no task's `files`, and design.md says "No output changes". The one-line change drops a null `cause` key, so that the output matches the page's `absent` (fix round two). Acceptable: no value or meaning changes.
- The `next-roadmap` fixture replaces `nextstate._tag_roadmap`, and the `006-bare` fixture finishes a run as escalated without an escalation. Acceptable: both are fixture inputs fed to the real producers.
- All tasks t1 to t4 are `done: true`.

## Contract

`json_outputs.py` matches design.md: API, problem strings, Null semantics, baseline and house rule. The page's required rows are complete, including `waiting.roadmap` as opaque.

## Unresolved test-review findings

| Test | Criterion | Finding |
|---|---|---|
| `test_263_json_outputs_acceptance.py::test_guard_the_producers_of_the_six_outputs_keep_schema_one` | AC-263.6 | criterion: the fixture-document checks of the six outputs live in t3's `test_json_outputs_contract.py`. That file is written and checks every listed field against the page, so this finding is resolved. |

## Mutation check (report only)

3 of 20 mutants tested in 87 s (time budget of 90 s, `--budget`); the score covers the tested ones.

3 of 3 mutants of the changed code were caught by the acceptance tests (100 %; spec 152, report only).
