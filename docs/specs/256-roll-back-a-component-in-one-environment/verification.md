# Verification — 256 Roll back a component in one environment

**Result:** pass
**Commit:** ca4f50f4 · **Base:** 488726cd · **Trace:** 8/8 criteria named by tests (`tests/cplat/test_256_rollback.py`)

| Criterion | Verdict | Tests | Implementation | Notes |
|---|---|---|---|---|
| AC-256.1 | met | `tests/cplat/test_256_rollback.py::test_dry_run_prints_current_previous_and_the_pr_that_set_the_current_version_and_changes_nothing`, `::test_dry_run_json_names_current_previous_and_the_setting_pr`, `::test_two_rollbacks_in_a_row_step_back_two_versions_and_never_return_to_the_rolled_back_one`, `::test_to_picks_an_older_version_the_environment_ran`, `::test_to_accepts_a_version_a_rollback_moved_away_from`, `::test_a_leading_v_in_to_is_the_plain_version_of_the_history` | `scripts/cplat/pinhistory.py:30` (changes), `scripts/cplat/pinhistory.py:52` (previous rule, skip set), `scripts/cplat/rollback.py:89` (`--to`, `v` strip), `scripts/cplat/rollback.py:66` (set-by PR), `scripts/cplat/rollback.py:194` (dry-run emits, writes nothing) | tests assert the exact `1.2.0 → 1.1.0` line, PR #41 and its title, the two-step `1.1.0 → 1.0.0`, and an untouched tree |
| AC-256.2 | met | `::test_a_rollback_opens_one_pr_that_changes_only_the_pin_and_its_manifests`, `::test_the_pr_body_names_the_pr_it_undoes_and_the_reason`, `::test_staging_and_prod_need_a_reason_of_three_words`, `::test_a_dev_rollback_needs_no_reason`, `::test_several_components_open_one_pr_that_moves_each_to_its_own_previous_version`, `::test_when_one_of_several_is_refused_nothing_is_written_for_any`, `::test_to_names_the_version_of_one_component_only`, `::test_a_prod_dry_run_needs_no_reason` | `scripts/cplat/rollback.py:203-220` (write pins, render, path check, one `open_pr`), `scripts/cplat/rollback_gates.py:14` (reason), `scripts/cplat/rollback_gates.py:81` (title), `scripts/cplat/rollback_gates.py:89` (branch), `scripts/cplat/rollback_gates.py:93` (body) | title asserted verbatim; all files under the component's staging overlay; other environments' pins unchanged. `sha-<40>` shortened to `sha-<7>` in the title is a design.md decision (72-char title rule); release tags appear in full. CI is the gitops repo's normal PR CI via `gitops.open_pr` |
| AC-256.3 | met | `::test_prod_without_confirm_stops_after_the_preview_with_exit_1`, `::test_prod_with_confirm_opens_the_pr_and_never_merges_it`, `::test_prod_says_the_digest_check_is_not_applied_in_the_output_and_the_pr_body`, `::test_prod_json_carries_the_digest_check_and_the_confirmation_state`, `::test_confirm_prod_belongs_to_env_prod`, `::test_an_unattended_run_never_rolls_back_prod`, `::test_an_unattended_run_rolls_back_dev_and_staging_only_where_the_autonomy_level_allows`, `::test_an_unattended_dry_run_is_allowed_at_any_level`, `::test_the_slash_command_gates_prod_on_the_persons_yes` | `scripts/cplat/rollback.py:197-201` (preview, ABOUT line, exit 1), `scripts/cplat/rollback.py:160` + `scripts/cplat/pinhistory.py:71` (digest line with dates), `scripts/cplat/rollback_gates.py:37` (unattended/autonomy), `scripts/cplat/rollback.py:223` (never merges), `plugins/instance/commands/rollback.md:13-15` (Hard rule, wait) | ABOUT line asserted verbatim; no `pr merge`/`--auto` gh call; digest line matched with date regex in output and body; observe refused, act allowed |
| AC-256.4 | met | `::test_no_instance_in_the_environment_is_refused`, `::test_an_environment_that_never_ran_another_version_is_refused`, `::test_a_target_image_that_left_the_registry_is_refused_naming_image_and_tag`, `::test_an_open_pr_that_changes_the_pin_is_refused_naming_its_url`, `::test_an_open_pr_for_another_component_or_environment_does_not_block`, `::test_to_a_version_the_environment_never_ran_is_refused` | `scripts/cplat/rollback.py:137` (no instance), `scripts/cplat/rollback.py:92` (never ran another), `scripts/cplat/rollback.py:153` (registry), `scripts/cplat/rollback.py:54,140` (open PR by files), `scripts/cplat/rollback.py:102` (`--to` not in history) | each asserts the exact single `ERROR:` line and an untouched tree with no PR |
| AC-256.5 | met | `::test_the_dev_form_of_promote_keeps_working`, `::test_a_dev_rollback_says_dev_follows_main` | `scripts/cplat/promote.py:235-237` (`_dev_pins_before` delegates to `pinhistory`), `scripts/cplat/rollback_gates.py:10` (DEV_LINE), `scripts/cplat/rollback.py:182`, `scripts/cplat/rollback_gates.py:115` | dev line asserted in dry-run, real-run output and PR body, absent for staging. `ran()` now drops `latest`, which the old set held; `model.write_pin` already refuses `latest` (`tests/cplat/test_gitops.py:539`), so the dev form behaves the same |
| AC-256.6 | met | `::test_a_component_with_a_database_gets_the_warning_in_the_preview_and_the_pr`, `::test_a_component_without_a_database_gets_no_warning`, `::test_the_database_warning_does_not_refuse_the_rollback` | `scripts/cplat/rollback_gates.py:67`, `scripts/cplat/rollback.py:155-159` (database `uses`, raw `migrate` key), `scripts/cplat/rollback_gates.py:113` (body) | full WARNING line asserted in JSON, text output and PR body; no downgrade code exists. The `migrate` branch (spec 259, not built yet) is covered by the unit test `tests/cplat/test_rollback_gates.py::test_db_warnings` only |
| AC-256.7 | met | `::test_promote_behaves_as_before`, `::test_no_template_carries_the_rollback_command` | `scripts/cplat/promote.py:235-237` (only change), diff touches no `templates/` file, no workflow | |
| AC-256.8 | met | `::test_the_promotion_command_names_instance_rollback_instead_of_reverting_the_pr`, `::test_the_delivery_guide_describes_the_rollback`, `::test_the_instance_plugin_ships_the_command`, `::test_a_changelog_fragment_lists_the_new_command` | `plugins/instance/commands/promote.md:22`, `docs/HOW-IT-WORKS.md:157-168`, `docs/changelog.d/256-roll-back-a-component.added.md:1`, `plugins/instance/.claude-plugin/plugin.json:3`, `.claude-plugin/marketplace.json:180` | guide covers the history rule, `--to`, prod gate, database warning, dev |

## Non-goals

No automatic rollback on smoke or alert, no downgrade migration or database restore, no `--all` or resource rollback, no external-package rollback. No template-owned layout (header, footer, navigation) changed. ✔

## Deviations from the plan

- `docs/adr/159-rollback-pins-from-environment-history.md` and `docs/adr/README.md` are in no task's `files`: the ADR that design.md names for this decision; acceptable.
- `docs/rules/register.yml` is in no task's `files`: the plan's `human_steps` rebaseline (reason "/instance:rollback adds one command prompt", two benchmark runs recorded); acceptable.
- `spec.md` status `approved` → `building`: lifecycle bookkeeping; acceptable.
- All tasks t1–t5 `done: true`. No `ux.md` for this spec.

## Contract

Matches `design.md`: CLI flags, check order (arguments, instance, open PR, history, registry, then autonomy, reason, confirmation), refusal lines, previous-version pseudocode, output lines, `--json` keys, branch, title and body. ✔ One extra refusal not in the table: `--to <current>` ("already runs") at `scripts/cplat/rollback.py:100` and a pin that differs from the history's newest value at `scripts/cplat/rollback.py:94` (design step 4 asks for that check, without fixing a line); acceptable.

## Deferred test approvals

| File | Rule | Reason | Looser |
|---|---|---|---|
| `tests/cplat/test_256_rollback.py` | assertions kept | `World.rollback` (line 79) drops the fixture's setup output with one `capsys.readouterr()` before the command, so `json.loads(out)` parses the command's output alone | no: no assertion, id or fixture data changed; the `not in out` checks now look at the command's output only, which is what the criteria state |

RESULT: pass

## Mutation check (report only)

Skipped: no mutation check for shape platform yet.
