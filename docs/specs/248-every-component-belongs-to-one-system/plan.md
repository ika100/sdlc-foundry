---
spec_id: 248-every-component-belongs-to-one-system
shape: platform
spec_hash: "c3eb16fca2d7"
summary: Every component (a library too) belongs to one system through .platform-app.yml and the system.yaml PR of /component:new; a repo holds one system (refused with split steps); the gitops-app template and shape are renamed system; the 6.0 domain model shows the Domain
tasks:
  - id: t0
    title: Move the system template's devbox.json to templates/system and point the root smoke-gitops recipe there
    files:
      - devbox.json
      - templates/gitops-app/devbox.json
      - templates/system/devbox.json
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t1
    title: Rename the template and shape gitops-app to system (folder, registry, detection, code, tests, CI)
    files:
      - shapes.yml
      - .github/dependabot.yml
      - .github/workflows/ci.yml
      - .github/workflows/e2e-upgrade-drill.yml
      - .github/workflows/e2e-upgrade.yml
      - .github/workflows/pages.yml
      - docs/UPGRADES.md
      - docs/templates.md
      - docs/requirements/platform-vision.md
      - docs/plan/spec-driven-bootstrap.md
      - docs/plan/issue-triage.md
      - docs/auto-merge.md
      - docs/ADOPTING.md
      - site/scripts/generate-reference.mjs
      - site/src/content/docs/scenarios/extend-the-platform.md
      - scripts/check-pins.py
      - scripts/ci-local.sh
      - scripts/detect-shape.sh
      - scripts/test-detect-shape.sh
      - scripts/test-plan.sh
      - scripts/e2e-scope.py
      - scripts/gate-samples.py
      - scripts/release-check.py
      - scripts/shapes.py
      - scripts/sync-template-copies.py
      - scripts/template-lint.py
      - scripts/cplat/core.py
      - scripts/cplat/addon.py
      - scripts/cplat/alertissues.py
      - scripts/cplat/alerts.py
      - scripts/cplat/appship.py
      - scripts/cplat/appship_done.py
      - scripts/cplat/appship_driver.py
      - scripts/cplat/appship_joint.py
      - scripts/cplat/appship_merge.py
      - scripts/cplat/appship_preflight.py
      - scripts/cplat/appship_report.py
      - scripts/cplat/appship_sched.py
      - scripts/cplat/appship_state.py
      - scripts/cplat/autonomycmd.py
      - scripts/cplat/benchmark/system/plan.md
      - scripts/cplat/benchmark/system/spec.md
      - scripts/cplat/compose.py
      - scripts/cplat/comprelease.py
      - scripts/cplat/console/actions.py
      - scripts/cplat/console/switcher.py
      - scripts/cplat/contract_copy.py
      - scripts/cplat/cplat.py
      - scripts/cplat/doctor.py
      - scripts/cplat/explore.py
      - scripts/cplat/failsum/gitops.py
      - scripts/cplat/gates.py
      - scripts/cplat/ghapp.py
      - scripts/cplat/ghapp_setup.py
      - scripts/cplat/gitops.py
      - scripts/cplat/headless.py
      - scripts/cplat/model.py
      - scripts/cplat/modelcmd.py
      - scripts/cplat/needs.py
      - scripts/cplat/newapp.py
      - scripts/cplat/newsvc.py
      - scripts/cplat/nextbuild.py
      - scripts/cplat/nextstate.py
      - scripts/cplat/notify.py
      - scripts/cplat/plugincheck.py
      - scripts/cplat/roadmap.py
      - scripts/cplat/secret_needs.py
      - scripts/cplat/shapecmd.py
      - scripts/cplat/ship.py
      - scripts/cplat/smoke.py
      - scripts/cplat/spec.py
      - scripts/cplat/spec_chain.py
      - scripts/cplat/spec_chain_remote.py
      - scripts/cplat/stages.py
      - scripts/cplat/staging.py
      - scripts/cplat/staging_deploy.py
      - scripts/cplat/status.py
      - scripts/cplat/sysplan.py
      - scripts/cplat/sysrelease.py
      - scripts/cplat/systemset.py
      - scripts/cplat/telemetry.py
      - scripts/cplat/tokens.py
      - scripts/cplat/triage_act.py
      - scripts/cplat/ui.py
      - scripts/cplat/update.py
      - scripts/cplat/upgrade.py
      - scripts/cplat/versions.py
      - scripts/cplat/waits.py
      - templates/gitops-app/.claude/project-notes.md
      - templates/gitops-app/.claude/settings.json.jinja
      - templates/gitops-app/.github/ISSUE_TEMPLATE/bug_report.yml
      - templates/gitops-app/.github/ISSUE_TEMPLATE/config.yml
      - templates/gitops-app/.github/ISSUE_TEMPLATE/feature_request.yml
      - templates/gitops-app/.github/dependabot.yml
      - templates/gitops-app/.github/workflows/specs.yml
      - templates/gitops-app/.github/workflows/alerts.yml
      - templates/gitops-app/.github/workflows/ci.yml
      - templates/gitops-app/.github/workflows/pin-dev.yml
      - templates/gitops-app/.github/workflows/pin-staging.yml
      - templates/gitops-app/.github/workflows/tokens.yml
      - templates/gitops-app/.gitignore
      - templates/gitops-app/.secrets.baseline.json
      - "templates/gitops-app/applications/{{ app_name }}/applicationset.yaml.jinja"
      - "templates/gitops-app/applications/{{ app_name }}/overlays/dev/.gitkeep"
      - "templates/gitops-app/applications/{{ app_name }}/overlays/prod/.gitkeep"
      - "templates/gitops-app/applications/{{ app_name }}/overlays/staging/.gitkeep"
      - "templates/gitops-app/applications/{{ app_name }}/system.yaml.jinja"
      - "templates/gitops-app/bootstrap/{{ app_name }}-root.yaml.jinja"
      - templates/gitops-app/copier.yml
      - templates/gitops-app/docs/plan/.gitkeep
      - templates/gitops-app/docs/specs/README.md
      - templates/gitops-app/observability/dashboards/claude-code-usage.json
      - templates/gitops-app/scripts/alert-poll.sh
      - templates/gitops-app/scripts/app-token.sh
      - templates/gitops-app/scripts/bootstrap.sh
      - templates/gitops-app/scripts/check-contract-pins.py
      - templates/gitops-app/scripts/check-k8s-labels.py
      - templates/gitops-app/scripts/check-policies.sh
      - templates/gitops-app/scripts/check-service-crds.py
      - templates/gitops-app/scripts/gate.sh
      - templates/gitops-app/scripts/local-cluster.sh
      - templates/gitops-app/scripts/operator-handover.sh
      - templates/gitops-app/scripts/pin.py
      - templates/gitops-app/scripts/plan.py
      - templates/gitops-app/scripts/ports.sh
      - templates/gitops-app/scripts/render.py
      - templates/gitops-app/scripts/spec-check.sh
      - templates/gitops-app/scripts/token-check.sh
      - templates/gitops-app/scripts/upgrade-check.py
      - templates/gitops-app/scripts/uv-script.sh
      - "templates/gitops-app/{{ _copier_conf.answers_file }}.jinja"
      - templates/gitops-app/CLAUDE.md.jinja
      - templates/gitops-app/README.md.jinja
      - templates/system/.claude/project-notes.md
      - templates/system/.claude/settings.json.jinja
      - templates/system/.github/ISSUE_TEMPLATE/bug_report.yml
      - templates/system/.github/ISSUE_TEMPLATE/config.yml
      - templates/system/.github/ISSUE_TEMPLATE/feature_request.yml
      - templates/system/.github/dependabot.yml
      - templates/system/.github/workflows/specs.yml
      - templates/system/.github/workflows/alerts.yml
      - templates/system/.github/workflows/ci.yml
      - templates/system/.github/workflows/pin-dev.yml
      - templates/system/.github/workflows/pin-staging.yml
      - templates/system/.github/workflows/tokens.yml
      - templates/system/.gitignore
      - templates/system/.secrets.baseline.json
      - "templates/system/applications/{{ app_name }}/applicationset.yaml.jinja"
      - "templates/system/applications/{{ app_name }}/overlays/dev/.gitkeep"
      - "templates/system/applications/{{ app_name }}/overlays/prod/.gitkeep"
      - "templates/system/applications/{{ app_name }}/overlays/staging/.gitkeep"
      - "templates/system/applications/{{ app_name }}/system.yaml.jinja"
      - "templates/system/bootstrap/{{ app_name }}-root.yaml.jinja"
      - templates/system/copier.yml
      - templates/system/docs/plan/.gitkeep
      - templates/system/docs/specs/README.md
      - templates/system/observability/dashboards/claude-code-usage.json
      - templates/system/scripts/alert-poll.sh
      - templates/system/scripts/app-token.sh
      - templates/system/scripts/bootstrap.sh
      - templates/system/scripts/check-contract-pins.py
      - templates/system/scripts/check-k8s-labels.py
      - templates/system/scripts/check-policies.sh
      - templates/system/scripts/check-service-crds.py
      - templates/system/scripts/gate.sh
      - templates/system/scripts/local-cluster.sh
      - templates/system/scripts/operator-handover.sh
      - templates/system/scripts/pin.py
      - templates/system/scripts/plan.py
      - templates/system/scripts/ports.sh
      - templates/system/scripts/render.py
      - templates/system/scripts/spec-check.sh
      - templates/system/scripts/token-check.sh
      - templates/system/scripts/upgrade-check.py
      - templates/system/scripts/uv-script.sh
      - "templates/system/{{ _copier_conf.answers_file }}.jinja"
      - templates/system/CLAUDE.md.jinja
      - templates/system/README.md.jinja
      - templates/cluster-gitops/scripts/system_render.py
      - templates/cluster-gitops/scripts/render.py
      - templates/cluster-gitops/scripts/check.py
      - templates/cluster-gitops/scripts/local-cluster.sh
      - templates/web-nextjs/CLAUDE.md.jinja
      - templates/web-nextjs/.github/workflows/ci.yml
      - templates/web-nextjs/docs/specs/README.md
      - templates/web-nextjs/docs/env-vars.md.jinja
      - templates/web-nextjs/docs/adr/000-bootstrap.md.jinja
      - templates/service-typescript/.github/workflows/ci.yml
      - templates/service-typescript/docs/specs/README.md
      - templates/service-typescript/docs/env-vars.md.jinja
      - templates/service-typescript/docs/adr/000-bootstrap.md.jinja
      - templates/service-typescript/CLAUDE.md.jinja
      - templates/service-python/.github/workflows/ci.yml
      - templates/service-python/docs/specs/README.md
      - templates/service-python/docs/env-vars.md
      - templates/service-python/docs/adr/000-bootstrap.md
      - templates/service-python/CLAUDE.md
      - templates/service-java/.github/workflows/ci.yml
      - templates/service-java/docs/specs/README.md
      - templates/service-java/docs/env-vars.md.jinja
      - templates/service-java/docs/adr/000-bootstrap.md.jinja
      - templates/service-java/CLAUDE.md.jinja
      - templates/service-go/.github/workflows/ci.yml
      - templates/service-go/docs/specs/README.md
      - templates/service-go/docs/env-vars.md.jinja
      - templates/service-go/docs/adr/000-bootstrap.md.jinja
      - templates/service-go/CLAUDE.md.jinja
      - templates/service-dotnet/.github/workflows/ci.yml
      - templates/service-dotnet/docs/specs/README.md
      - templates/service-dotnet/docs/env-vars.md.jinja
      - templates/service-dotnet/docs/adr/000-bootstrap.md.jinja
      - templates/service-dotnet/CLAUDE.md.jinja
      - templates/library-typescript/docs/specs/README.md
      - templates/library-python/docs/specs/README.md
      - templates/library-java/docs/specs/README.md
      - templates/library-dotnet/docs/specs/README.md
      - tests/cplat/broker_fixtures.py
      - tests/cplat/chain_support.py
      - tests/cplat/cluster_fixtures.py
      - tests/cplat/fixtures/e2e_scope_134_prs.json
      - tests/cplat/fixtures/gates/main-run-view.json
      - tests/cplat/fixtures/gates/manifest.yml
      - tests/cplat/fixtures/gates/tag-run-view.json
      - tests/cplat/fixtures/plans/001-todo-list.md
      - tests/cplat/fixtures/specs/001-todo-list/spec.md
      - tests/cplat/gates130_support.py
      - tests/cplat/land220_world.py
      - tests/cplat/model_fixtures.py
      - tests/cplat/resources_fixtures.py
      - tests/cplat/scale_fixtures.py
      - tests/cplat/support216.py
      - tests/cplat/support237.py
      - tests/cplat/support_110.py
      - tests/cplat/support_228.py
      - tests/cplat/support_242.py
      - tests/cplat/support_243.py
      - tests/cplat/support_245.py
      - tests/cplat/system_fixtures.py
      - tests/cplat/test_109_chain_remote.py
      - tests/cplat/test_109_review_fixes.py
      - tests/cplat/test_110_copy.py
      - tests/cplat/test_110_pins.py
      - tests/cplat/test_110_prompts.py
      - tests/cplat/test_1165_driver_pid.py
      - tests/cplat/test_1167_next_open_prod_pr.py
      - tests/cplat/test_1225_next_timeouts.py
      - tests/cplat/test_124_actions.py
      - tests/cplat/test_124_command.py
      - tests/cplat/test_130_empty_gates.py
      - tests/cplat/test_130_gate_sh.py
      - tests/cplat/test_1371_system_ship_preflight.py
      - tests/cplat/test_142_bootstrap_ff.py
      - tests/cplat/test_144_joint_pr.py
      - tests/cplat/test_144_pin_dev_marker.py
      - tests/cplat/test_1470_pin_ci_once.py
      - tests/cplat/test_148_transient_errors.py
      - tests/cplat/test_154_journey_6_findings.py
      - tests/cplat/test_155_repo_sessions.py
      - tests/cplat/test_164_journey_7_findings.py
      - tests/cplat/test_179_plan.py
      - tests/cplat/test_179_platform_notify.py
      - tests/cplat/test_184_template_lint.py
      - tests/cplat/test_186_system_ship.py
      - tests/cplat/test_186_templates.py
      - tests/cplat/test_188_explore_context.py
      - tests/cplat/test_189_template_image_scan.py
      - tests/cplat/test_190_automatic_staging.py
      - tests/cplat/test_190_environment_limit.py
      - tests/cplat/test_192_screen.py
      - tests/cplat/test_192_stages.py
      - tests/cplat/test_197_test_limits.py
      - tests/cplat/test_199_grafana.py
      - tests/cplat/test_199_system_ship.py
      - tests/cplat/test_201_system_split.py
      - tests/cplat/test_207_agents.py
      - tests/cplat/test_209_uv_script.py
      - tests/cplat/test_214_service_typescript.py
      - tests/cplat/test_215_library_typescript.py
      - tests/cplat/test_216_driver.py
      - tests/cplat/test_217_library_java.py
      - tests/cplat/test_218_service_dotnet.py
      - tests/cplat/test_221_library_dotnet.py
      - tests/cplat/test_226_render.py
      - tests/cplat/test_228_docs.py
      - tests/cplat/test_228_render.py
      - tests/cplat/test_231_copy_and_pins.py
      - tests/cplat/test_235_check.py
      - tests/cplat/test_235_templates.py
      - tests/cplat/test_242_templates.py
      - tests/cplat/test_243_doctor_delivery.py
      - tests/cplat/test_245_roadmap_file.py
      - tests/cplat/test_245_roadmap_next.py
      - tests/cplat/test_251_system_set_environments.py
      - tests/cplat/test_425_operator_handover.py
      - tests/cplat/test_alertissues.py
      - tests/cplat/test_alerts_doctor.py
      - tests/cplat/test_alerts_render.py
      - tests/cplat/test_alerts_template.py
      - tests/cplat/test_appship_097.py
      - tests/cplat/test_appship_gate_126.py
      - tests/cplat/test_backup_117.py
      - tests/cplat/test_backup_117_cmds.py
      - tests/cplat/test_broker_119.py
      - tests/cplat/test_broker_119_cmds.py
      - tests/cplat/test_bucket_116.py
      - tests/cplat/test_bucket_116_cmds.py
      - tests/cplat/test_budget.py
      - tests/cplat/test_cache_118_cmds.py
      - tests/cplat/test_cache_url_127.py
      - tests/cplat/test_ci_templates.py
      - tests/cplat/test_cluster_125_bootstrap.py
      - tests/cplat/test_cluster_125_delivery.py
      - tests/cplat/test_cluster_down_name_1182.py
      - tests/cplat/test_cluster_ports.py
      - tests/cplat/test_cluster_ui.py
      - tests/cplat/test_cluster_up_waits_1192.py
      - tests/cplat/test_commands_114.py
      - tests/cplat/test_compose_apis.py
      - tests/cplat/test_console_actions.py
      - tests/cplat/test_console_preview.py
      - tests/cplat/test_coordinator_round_trips.py
      - tests/cplat/test_credentials_128_render.py
      - tests/cplat/test_credentials_128_update.py
      - tests/cplat/test_db_pull_visible_925.py
      - tests/cplat/test_deploy_checks.py
      - tests/cplat/test_deps_parse.py
      - tests/cplat/test_deps_patch.py
      - tests/cplat/test_deps_templates.py
      - tests/cplat/test_e2e_scope_134.py
      - tests/cplat/test_generated_repos.py
      - tests/cplat/test_ghapp_setup.py
      - tests/cplat/test_gitops.py
      - tests/cplat/test_land_wait_924.py
      - tests/cplat/test_logs_render_182.py
      - tests/cplat/test_migrate_114.py
      - tests/cplat/test_model.py
      - tests/cplat/test_model_callers.py
      - tests/cplat/test_newapp.py
      - tests/cplat/test_newsvc.py
      - tests/cplat/test_next_dev_pin_1236.py
      - tests/cplat/test_next_system_spec_921.py
      - tests/cplat/test_plan.py
      - tests/cplat/test_platform_shape_123.py
      - tests/cplat/test_plugins_114.py
      - tests/cplat/test_release_target_138.py
      - tests/cplat/test_resources_115.py
      - tests/cplat/test_scale_120_cmds.py
      - tests/cplat/test_scan_generated_420.py
      - tests/cplat/test_seaweedfs_operator_first_926.py
      - tests/cplat/test_secret_needs.py
      - tests/cplat/test_service_crds.py
      - tests/cplat/test_service_ref.py
      - tests/cplat/test_service_url_1240.py
      - tests/cplat/test_ship.py
      - tests/cplat/test_ship_checks.py
      - tests/cplat/test_smoke_091_run.py
      - tests/cplat/test_smoke_091_ship.py
      - tests/cplat/test_smoke_091_spec.py
      - tests/cplat/test_spec.py
      - tests/cplat/test_spec_agents.py
      - tests/cplat/test_spec_driven.py
      - tests/cplat/test_staging_093_setting.py
      - tests/cplat/test_staging_093_ship.py
      - tests/cplat/test_sync_template_copies.py
      - tests/cplat/test_system_plan_publish.py
      - tests/cplat/test_system_render_114.py
      - tests/cplat/test_system_set.py
      - tests/cplat/test_tags_and_wait.py
      - tests/cplat/test_telemetry.py
      - tests/cplat/test_telemetry_more.py
      - tests/cplat/test_update_121_fleet.py
      - tests/cplat/test_update_127.py
      - tests/cplat/test_update_doctor.py
      - tests/cplat/test_update_lost.py
      - tests/cplat/test_upgrade_121.py
      - tests/cplat/test_upgrade_121_cmds.py
      - tests/cplat/test_upgrade_121_ops.py
      - tests/cplat/test_upgrade_191_release_ci.py
      - tests/cplat/test_upgrade_check_external.py
      - tests/cplat/test_validate.py
      - tests/cplat/upgrade_fixtures.py
      - tests/cplat/zz_gen228.json
      - tests/e2e/cluster.sh
      - tests/e2e/clusters.sh
      - tests/e2e/external-namespace.sh
      - tests/e2e/lib/upgrade-system.sh
      - tests/e2e/run.sh
      - tests/fixtures/plans/bad-cycle.md
      - tests/fixtures/plans/billing.md
    covers: [AC-248.8, AC-248.9]
    parallel_safe: false
    depends_on: [t0]
    done: true
  - id: t2
    title: One system per repo in find_app, Model.deploys, and the systemrepo reader
    files:
      - scripts/cplat/gitops.py
      - scripts/cplat/model.py
      - scripts/cplat/systemrepo.py
      - scripts/cplat/appship_state.py
      - scripts/cplat/appship_joint.py
      - scripts/cplat/explore.py
      - tests/cplat/test_gitops.py
      - tests/cplat/test_188_explore_context.py
    covers: [AC-248.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: System renderer refuses several systems and says nothing to deploy for a library-only system
    files:
      - templates/system/scripts/render.py
      - templates/cluster-gitops/scripts/system_render.py
    covers: [AC-248.3, AC-248.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: platform update refuses a repo with several systems, prints the split steps, names the template path rewrite
    files:
      - scripts/cplat/splitsteps.py
      - scripts/cplat/update.py
      - tests/cplat/test_migrate_114.py
    covers: [AC-248.6, AC-248.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t9a
    title: Prompts, plugin manifests and rules say system repo; component new/add and system new prompts follow the new flags
    files:
      - .claude-plugin/marketplace.json
      - plugins/api/.claude-plugin/plugin.json
      - plugins/api/commands/list.md
      - plugins/app/.claude-plugin/plugin.json
      - plugins/component/.claude-plugin/plugin.json
      - plugins/component/README.md
      - plugins/component/commands/add.md
      - plugins/component/commands/explore.md
      - plugins/component/commands/new.md
      - plugins/component/commands/plan.md
      - plugins/component/commands/release.md
      - plugins/component/commands/remove.md
      - plugins/component/commands/set.md
      - plugins/component/commands/ship.md
      - plugins/component/commands/spec.md
      - plugins/component/references/ship-finish.md
      - plugins/component/references/spec-from-plan.md
      - plugins/gitops/.claude-plugin/plugin.json
      - plugins/gitops/README.md
      - plugins/instance/.claude-plugin/plugin.json
      - plugins/instance/commands/promote.md
      - plugins/instance/commands/secret.md
      - plugins/issue/.claude-plugin/plugin.json
      - plugins/issue/commands/triage.md
      - plugins/platform/.claude-plugin/plugin.json
      - plugins/platform/commands/ui.md
      - plugins/platform/commands/update.md
      - plugins/resource/.claude-plugin/plugin.json
      - plugins/resource/commands/add.md
      - plugins/resource/commands/backup.md
      - plugins/resource/commands/query.md
      - plugins/resource/commands/remove.md
      - plugins/resource/commands/restore.md
      - plugins/resource/commands/upgrade.md
      - plugins/shared/.claude-plugin/plugin.json
      - plugins/shared/agents/security.md
      - plugins/svc-dotnet/.claude-plugin/plugin.json
      - plugins/svc-dotnet/agents/deployment.md
      - plugins/svc-dotnet/agents/observability.md
      - plugins/svc-go/.claude-plugin/plugin.json
      - plugins/svc-go/agents/deployment.md
      - plugins/svc-go/agents/observability.md
      - plugins/svc-java/.claude-plugin/plugin.json
      - plugins/svc-java/agents/deployment.md
      - plugins/svc-java/agents/observability.md
      - plugins/svc-ts/.claude-plugin/plugin.json
      - plugins/svc-ts/agents/deployment.md
      - plugins/svc-ts/agents/observability.md
      - plugins/svc/.claude-plugin/plugin.json
      - plugins/svc/agents/architect.md
      - plugins/svc/agents/deployment.md
      - plugins/svc/agents/observability.md
      - plugins/svc/agents/product-manager.md
      - plugins/svc/skills/spec-format/references/plan.md
      - plugins/system/.claude-plugin/plugin.json
      - plugins/system/README.md
      - plugins/system/agents/planner.md
      - plugins/system/commands/autonomy.md
      - plugins/system/commands/explore.md
      - plugins/system/commands/new.md
      - plugins/system/commands/plan.md
      - plugins/system/commands/release.md
      - plugins/system/commands/restore.md
      - plugins/system/commands/set.md
      - plugins/system/commands/spec.md
      - plugins/system/commands/status.md
      - plugins/web/.claude-plugin/plugin.json
      - plugins/web/agents/deployment.md
      - plugins/web/agents/observability.md
      - docs/rules/register.yml
      - docs/rules/plugins/component/commands/add.yml
      - docs/rules/plugins/component/commands/explore.yml
      - docs/rules/plugins/component/commands/new.yml
      - docs/rules/plugins/component/references/spec-from-plan.yml
      - docs/rules/plugins/svc-dotnet/agents/deployment.yml
      - docs/rules/plugins/svc-dotnet/agents/observability.yml
      - docs/rules/plugins/svc-go/agents/deployment.yml
      - docs/rules/plugins/svc-go/agents/observability.yml
      - docs/rules/plugins/svc-ts/agents/deployment.yml
      - docs/rules/plugins/svc-ts/agents/observability.yml
      - docs/rules/plugins/svc/agents/architect.yml
      - docs/rules/plugins/svc/agents/deployment.yml
      - docs/rules/plugins/svc/agents/observability.yml
      - docs/rules/plugins/svc/agents/product-manager.yml
      - docs/rules/plugins/system/commands/explore.yml
      - docs/rules/plugins/system/commands/new.yml
      - docs/rules/plugins/system/commands/ship.yml
      - docs/rules/plugins/web/agents/deployment.yml
      - docs/rules/plugins/web/agents/observability.yml
    covers: [AC-248.1, AC-248.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t9b
    title: User docs say system repo; the 6.0 domain model with the Domain; ADR-150 line; split guide section; BREAKING changelog fragment
    files:
      - CLAUDE.md
      - CONTRIBUTING.md
      - docs/AGENTS.md
      - docs/ARCHITECTURE.md
      - docs/DOMAIN-MODEL.md
      - docs/GLOSSARY.md
      - docs/HOW-IT-WORKS.md
      - docs/USER-JOURNEY.md
      - docs/CLUSTERS.md
      - docs/autonomy.md
      - docs/console.md
      - docs/dispatch.md
      - docs/self-hosted-runners.md
      - docs/unattended-delivery.md
      - docs/requirements/end-to-end-scenario.md
      - docs/img/model-system.svg
      - docs/adr/150-domains-are-github-orgs-built-when-needed.md
      - docs/changelog.d/248-every-component-belongs-to-one-system.changed.md
      - site/src/content/docs/concepts/addons.md
      - site/src/content/docs/concepts/gitops-model.md
      - site/src/content/docs/concepts/shapes.md
      - site/src/content/docs/scenarios/promote-safely.md
    covers: [AC-248.5, AC-248.6, AC-248.9, AC-248.10]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: Deploy, pin, release and deploy tokens decided by the shape; a library-only system needs no deploy secret
    files:
      - scripts/cplat/ship.py
      - scripts/cplat/smoke.py
      - scripts/cplat/comprelease.py
      - scripts/cplat/spec_chain.py
      - scripts/cplat/spec_chain_remote.py
      - scripts/cplat/nextbuild.py
      - scripts/cplat/tokens.py
      - scripts/cplat/shipcontext.py
      - scripts/cplat/secret_needs.py
    covers: [AC-248.3, AC-248.4]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t5
    title: Doctor and system status say nothing to deploy once; doctor reports a component no system lists
    files:
      - scripts/cplat/doctor.py
      - scripts/cplat/status.py
    covers: [AC-248.3, AC-248.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t6
    title: component new needs --system and lists the component; component add --system OWNER/REPO from anywhere; system new lists every component
    files:
      - scripts/cplat/newsvc.py
      - scripts/cplat/compose.py
      - scripts/cplat/newapp.py
      - tests/cplat/conftest.py
      - tests/cplat/test_newsvc.py
      - tests/cplat/test_newapp.py
      - tests/cplat/test_gitops.py
      - tests/cplat/test_commands_114.py
      - tests/cplat/test_plugins_114.py
      - tests/cplat/test_nouns_114.py
      - tests/cplat/test_spec_driven.py
      - tests/cplat/test_214_service_typescript.py
      - tests/cplat/test_215_library_typescript.py
      - tests/cplat/test_217_library_java.py
      - tests/cplat/test_218_service_dotnet.py
      - tests/cplat/test_221_library_dotnet.py
      - tests/cplat/test_204_service_java_boot4.py
      - tests/cplat/test_148_transient_errors.py
      - tests/cplat/test_1360_publish_ghe.py
      - tests/cplat/test_1445_web_hydration.py
      - tests/cplat/test_component_new_network_1245.py
      - tests/cplat/test_onboarding_plugins_1339.py
      - tests/cplat/test_java_database.py
      - tests/cplat/test_fast_suite_112.py
      - tests/cplat/test_ci_extra.py
      - tests/cplat/test_smoke_091_templates.py
      - tests/cplat/test_web_e2e_port_479.py
    covers: [AC-248.1, AC-248.2, AC-248.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t7
    title: fleet update reports component repos that no system repo of the owner lists
    files:
      - scripts/cplat/fleet.py
    covers: [AC-248.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 248 Every component belongs to one system, one system per repo

The contract is in [design.md](design.md). The repo model rule is recorded in [ADR-160](../../adr/160-every-component-belongs-to-one-system.md). Levels:

- **t0** goes first: it holds only the devbox manifests.
- **t1** comes next: the atomic rename.
- **t2, t3, t8, t9a and t9b** run in parallel after t1.
- **t4, t5, t6 and t7** run in parallel after t2, which provides `systemrepo`, `Model.deploys` and the refusal in `find_app`.

## t0 — Move the system template's devbox.json to templates/system and point the root smoke-gitops recipe there

**Files:** devbox.json, templates/gitops-app/devbox.json, templates/system/devbox.json
**Covers:** none (manifests only)
**Goal:** the devbox manifests of the rename land on their own, as the build's rule for manifests requires. t1 moves the rest of the folder right after.

**Implementation notes:**
- `git mv templates/gitops-app/devbox.json templates/system/devbox.json`, with no change to its content. A library-only system passes `validate` unchanged: its rendered ApplicationSets and root application give kubeconform resources to count.
- Root `devbox.json`: in `smoke-gitops`, `./templates/gitops-app` becomes `./templates/system`. The script name stays the same.
- Until t1 merges, the template folder is split in two (t1 depends on t0 and runs next). Do not run `smoke-gitops` in between.

**Done when:** both files are valid JSON (`devbox run validate` jq-checks the manifests) and `templates/gitops-app/devbox.json` is gone.

## t1 — Rename the template and shape gitops-app to system (folder, registry, detection, code, tests, CI)

**Files:** see the metadata. In short: the rest of `templates/gitops-app/**` moved to `templates/system/**` (t0 already moved `devbox.json`), `shapes.yml`, `scripts/shapes.py`, `scripts/detect-shape.sh`, every `scripts/**` file that names `gitops-app`, `scripts/cplat/core.py`, the cluster template's copies and references, component templates' wording, root CI files, the docs that name the template path (PRD table included), the site generator, and every test that names the shape or the path.
**Covers:** AC-248.8, AC-248.9
**Goal:** after this task the platform knows the shape `system` with template `templates/system`. Old ids and paths found in a repo are read as `system`, and `gitops-app` as input fails as an unknown shape. No script, template or `cplat` message says `gitops-app`, except the repo topic, the Kubernetes label `app.kubernetes.io/managed-by: gitops-app` and the 4.x reference renderer `scripts/cplat/assets/render_v4.py` (design decisions 2 and 3).

**Implementation notes:**
- `git mv` every remaining file of `templates/gitops-app/` to `templates/system/`. Change the template's own text: the `copier.yml` header and bootstrap commit message, `CLAUDE.md.jinja` ("a `system` repo"), `README.md.jinja`, the `pin-staging.yml` PR text ("system repo CI"), and the `local-cluster.sh` comment.
- `shapes.yml`: change the entry to id/template `system` and add `formerly: {ids: [gitops-app], copier_src: [templates/gitops-app]}`. In `scripts/shapes.py`, add `canonical()` and `copier_srcs()`, validate `formerly`, set `NO_DEPS = {"system", "cluster-gitops"}`, and add the `detect-shape.sh` case check for former sources. In `scripts/detect-shape.sh`, add the `templates/system` case, map `templates/gitops-app` to `system`, and make the sniff print `system`. Update `test-detect-shape.sh` to match.
- Canonicalize stored values: `core.read_stamp` (`shape`), `spec.py` when it loads a spec's meta (an existing system repo spec with `shape: gitops-app` validates as `system`), `templates/system/scripts/plan.py` (`SHAPES` holds `system`; a plan entry `shape: gitops-app` reads as `system`), and `appship_state.plan_repos`. Detection by `_src_path` goes through `shapes.copier_srcs`: `compose.shape_of`, `newapp._is_repo`, `fleet.is_platform` (fleet's `templates` set includes the former source).
- Replace every `== "gitops-app"` / `!= "gitops-app"` / tuple membership with `"system"`. Grep `scripts/` for the literal, and also for `"gitops" / "app"` built paths. `newsvc.resolve` refuses `--type gitops-app` and `--type system` as an unknown shape and lists the valid shapes.
- Messages and docstrings: say "system repo" (for example `shapecmd.route` `unsupported`, `ship.GITOPS_TOKEN_FIX`, `tokens.SECRETS["GITOPS_TOKEN"].needs`, `gitops.find_app` hint, `sysrelease.NOT_GITOPS`, the `smoke`/`staging` reasons). Leave `console/switcher.py` `TOPIC = "gitops-app"` (the topic) unchanged.
- Paths: `check-pins.py`, `versions.py`, `contract_copy.py`, `doctor.py`, `spec.py`, `release-check.py`, `e2e-scope.py`, `sync-template-copies.py` (`APP`), `template-lint.py`, `ci-local.sh`, `test-plan.sh`, `.github/workflows/*` and `.github/dependabot.yml`, `site/scripts/generate-reference.mjs`. Keep the platform CI job ids unchanged and change only their paths and labels. `tests/e2e/lib/upgrade-system.sh` creates from the previous release's `templates/gitops-app` and updates to `templates/system`.
- Docs that name the path: change `docs/requirements/platform-vision.md` §4 (which `shapes.py check` reads), `docs/templates.md`, `docs/ADOPTING.md`, `docs/UPGRADES.md`, `docs/auto-merge.md` (its link) and the two `docs/plan/*.md`, and the site scenario page. Leave history (specs, ADRs, released changelog sections) as it is.
- Tests: change the literal shape and path expectations, fixtures (`e2e_scope_134_prs.json` paths, gate fixtures, plan/spec fixtures, `zz_gen228.json`) and copies of the renderer path. Add to `tests/cplat/test_platform_shape_123.py` a case for each new registry rule: a former id is canonical, a former `copier_src` is detected, and an input `gitops-app` is refused.
- Do not change behaviour beyond the rename. Required `--system`, one system per repo and nothing to deploy come in later tasks.

**Done when:** `uv run scripts/shapes.py check`, `uv run scripts/sync-template-copies.py --check`, `bash scripts/test-detect-shape.sh`, `bash scripts/test-plan.sh` and `devbox run test` pass. The AC-248.8 acceptance tests for list, validate and detect, the topic, and the refusal of `gitops-app` as input pass. A grep of `scripts/` and `templates/` for `gitops-app` finds only the topic constant, the `managed-by` labels, `render_v4.py`, `formerly` and the detection of the former source.

## t2 — One system per repo in find_app, Model.deploys, and the systemrepo reader

**Files:** scripts/cplat/gitops.py, scripts/cplat/model.py, scripts/cplat/systemrepo.py, scripts/cplat/appship_state.py, scripts/cplat/appship_joint.py, scripts/cplat/explore.py, tests/cplat/test_gitops.py, tests/cplat/test_188_explore_context.py
**Covers:** AC-248.5
**Goal:** every system, component, resource and instance command refuses a repo with several systems with the one line of the contract, before it changes anything. The shared pieces that t4 to t7 build on exist: `systemrepo` and `Model.deploys`.

**Implementation notes:**
- `gitops.SEVERAL_SYSTEMS` (a format string) and `gitops.find_app`: with more than one `applications/*/system.yaml`, raise `PlatformError(SEVERAL_SYSTEMS.format(...))` with no hint, before the `app` lookup. Keep the 4.x `NotMigrated` branch first.
- `appship_state` (the loop at its `glob("*/system.yaml")`), `appship_joint` (its loop) and `explore` (its own glob) call `gitops.find_app` instead. Drop `explore`'s "with several" help text.
- `model.Model.deploys`: `True` when any component's `type` is not `library`.
- New `systemrepo.py`, as the contract describes: `gh` seam, `read`, `check`, `lists`, `clone`. Read through `gh api repos/<slug>` (permissions), `repos/<slug>/contents/applications` (directories), and `repos/<slug>/contents/applications/<d>/system.yaml` (raw). Parse with `model.build`, or plain YAML for `components.*.repo`.
- Adjust `tests/cplat/test_gitops.py` and `test_188_explore_context.py` cases that relied on two systems in one repo.

**Done when:** the AC-248.5 acceptance tests for commands pass (a two-system fixture: exit 1, the one line, `git status` clean). Unit cases of `systemrepo` with a stubbed `gh` cover each reason line. `devbox run test-fast` passes.

## t3 — System renderer refuses several systems and says nothing to deploy for a library-only system

**Files:** templates/system/scripts/render.py, templates/cluster-gitops/scripts/system_render.py
**Covers:** AC-248.3, AC-248.5
**Goal:** `devbox run render` and every recipe built on `render.py` stop on a repo with several systems before writing. A system of only libraries renders, prints `nothing to deploy` once, and passes `validate`, `quality`, `test-fast` and `ci`.

**Implementation notes:**
- In `main()`, right after the 4.x check: when `len(apps) > 1`, print `ERROR: <SEVERAL_SYSTEMS line>` on stderr and return 1. Use the same text as `gitops.SEVERAL_SYSTEMS` (a test compares them).
- After `load_system`: when every component is a library, print the `nothing to deploy: …` line once on stdout (both render and `--check`), and render what is rendered today (ApplicationSets with no component, the root). Never `ERROR`. Keep `--check`'s `nothing_compared` from firing: the ApplicationSets and the root are compared.
- `devbox.json` is not part of this task. The `validate` recipe already counts the ApplicationSet and root resources, so a library-only system passes it. If it does not, stop and report it for a re-plan rather than editing `devbox.json`.
- `uv run scripts/sync-template-copies.py` rewrites `system_render.py`.

**Done when:** the AC-248.5 render acceptance tests and the AC-248.3 renderer and quality tests pass, `uv run scripts/sync-template-copies.py --check` is clean, and `devbox run test-fast` passes.

## t8 — platform update refuses a repo with several systems, prints the split steps, names the template path rewrite

**Files:** scripts/cplat/splitsteps.py, scripts/cplat/update.py, tests/cplat/test_migrate_114.py
**Covers:** AC-248.6, AC-248.8
**Goal:** `/platform:update` (`--migrate` and `--dry-run` too) on a system repo with several systems changes nothing and prints the numbered split steps of the contract. A repo still on `templates/gitops-app` gets the one line naming the rewrite in the update's commit.

**Implementation notes:**
- New `splitsteps.py`: `systems(repo)`, `keeper(repo_name, systems)` (the `<s>-gitops` match, else the first by name), `owner(repo)` (origin, else `github_org`), `components(app_dir)` (names from `system.yaml`; a 4.x `services.yaml` repo reads its services), `text(...)` and `refusal(repo) -> PlatformError | None`. The step wording is exactly the contract's, and step 5 holds the prune warning.
- `update.resolve`: after the shape is known and before the clean-tree check's side effects, `if shape == "system" and (err := splitsteps.refusal(repo)): raise err`.
- `update.execute`: read the old `_src_path` before the rewrite. When it ended in `templates/gitops-app`, append the `template path: …` line to `r.did`. The rewrite itself already goes into the one commit.
- Adjust any `test_migrate_114.py` case that migrated a two-system 4.x repo: it now expects the refusal.

**Done when:** the AC-248.6 acceptance tests (keeper rule, order, one block per moving system, nothing changed, `--dry-run`) and the AC-248.8 update-line test pass, and `devbox run test-fast` passes.

## t9a — Prompts, plugin manifests and rules say system repo; component new/add and system new prompts follow the new flags

**Files:** see the metadata (plugins, `.claude-plugin/marketplace.json`, `docs/rules/**`).
**Covers:** AC-248.1, AC-248.9
**Goal:** no command prompt or agent says `gitops-app`. They say "system repo" or `system`, keeping the topic. The prompts of `/component:new`, `/component:add` and `/system:new` describe the new behaviour.

**Implementation notes:**
- Replace "gitops-app repo" with "system repo" and "gitops-app" (the shape) with `system` in every listed prompt, README and `plugin.json` description. Leave the topic `gitops-app` where a prompt names it.
- `component/commands/new.md`: `--system OWNER/REPO` is required for every type. Without it the command fails naming `/system:new`. It opens the system PR and shows its URL. On a failed PR it shows the `/component:add … --system …` line and the repo is kept. `component/commands/add.md`: `--system OWNER/REPO` runs from any directory, and a library is listed too. `system/commands/new.md`: every component is listed, and a library-only system has nothing to deploy.
- For each rule that is added or changed, add a register entry with its reason under `docs/rules/` (`cplat platform rules check`). Keep the prompts within the byte baseline. If they grow, rebaseline with `cplat platform rules rebaseline --reason "<why>"` after the benchmark.
- Bump every changed plugin (patch for wording, minor for `component` and `system`) in its `plugin.json` and in `.claude-plugin/marketplace.json`.

**Done when:** `cplat platform rules check` and `devbox run validate` pass, and the AC-248.9 prompt search finds `gitops-app` only for the topic.

## t9b — User docs say system repo; the 6.0 domain model with the Domain; ADR-150 line; split guide section; BREAKING changelog fragment

**Files:** see the metadata.
**Covers:** AC-248.5, AC-248.6, AC-248.9, AC-248.10
**Goal:** the user docs say "system repo" or `system` (history excepted). The domain model of 6.0 shows the whole picture. The cluster guide has the split section that the refusal links to. The changelog fragment marks the change BREAKING.

**Implementation notes:**
- `docs/DOMAIN-MODEL.md`:
  - Status: 6.0.
  - System, Component, API, Resource and Cluster are built. The Domain is decided and built when one of ADR-150's three triggers holds: a second team or an organization with its own owners uses the platform, an adoption on GitHub Enterprise, or the maintainer's organizations move to a paid plan.
  - State "every component belongs to one system (a library too, through `.platform-app.yml`)" and "a repo holds one system", and link ADR-160.
  - Nouns table "Today" row: "system repo".
  - Remove "a cluster without a cluster repo hosts just the one system" only where spec 247 has not already changed it. Keep 247's wording if present.
- `docs/img/model-system.svg`: add a Domain band above the System, marked "decided, built when needed", in the repo's SVG style. System, Component, API, Resource and Cluster are shown as built.
- `docs/adr/150-…md`: add one line under Consequences: the 6.0 layout (every component in one system, one system per repo, the cluster repo; ADR-160) is what the Domain builds on, and the Domain can arrive in a minor release.
- `docs/CLUSTERS.md`: add the new section `## Splitting a repo with several systems`, whose anchor is `#splitting-a-repo-with-several-systems`. It holds the five steps of AC-248.6, the keeper rule and the prune warning.
- `docs/GLOSSARY.md`: add "system repo", and say that the shape is `system`.
- Wording in the other listed docs, `CLAUDE.md`, `CONTRIBUTING.md` and the site concept pages: "system repo", template `templates/system`.
- `docs/changelog.d/248-every-component-belongs-to-one-system.changed.md`: one paragraph starting `**BREAKING — every component belongs to one system, one system per repo, the template and shape are called system** (spec 248).`, followed by what changes (`/component:new --system` required, a library listed too, a repo with several systems refused with split steps, `gitops-app` renamed `system`, doctor and fleet report unlisted components) and `**Action:**` (split a repo with several systems, run `/platform:update`, list unlisted components with `/component:add <name> --system <owner>/<repo>`).

**Done when:** `uv run scripts/check-docs.py` (or `devbox run quality`), the Markdown link check and the AC-248.10 and AC-248.9 docs tests pass.

## t4 — Deploy, pin, release and deploy tokens decided by the shape; a library-only system needs no deploy secret

**Files:** scripts/cplat/ship.py, scripts/cplat/smoke.py, scripts/cplat/comprelease.py, scripts/cplat/spec_chain.py, scripts/cplat/spec_chain_remote.py, scripts/cplat/nextbuild.py, scripts/cplat/tokens.py, scripts/cplat/shipcontext.py, scripts/cplat/secret_needs.py
**Covers:** AC-248.3, AC-248.4
**Goal:** a library with `.platform-app.yml` ships, releases and runs its token checks exactly as a 5.x library without the file. The token checks of a library-only system repo need no deploy secret and say `nothing to deploy` once.

**Implementation notes:**
- Add `ship.deploy_targets(repo)` next to `gitops_apps`: `[]` when `shapecmd.resolve(repo)` gives a registry shape with `deployable: false` (canonical id), else `gitops_apps(repo)`. An unresolvable shape keeps the links.
- Use it in: `ship.missing_gitops_token`, `ship._app_mode`, `ship.deploy` (the `env_context_for` call and the apps after the deployable check), `smoke` (`main`'s apps and `env_context_for`), `comprelease._apps`, `spec_chain` (deploy link `n/a`, reason `not deployable (library)`), `spec_chain_remote` (pin reads), `nextbuild` (deploy document), `shipcontext`, `secret_needs.is_needed("GITOPS_TOKEN")` and `tokens._gitops_app` (no target, with the reason `the repo is a library: nothing to deploy`).
- `secret_needs`: `SERVICE_REPOS_READ_TOKEN` and `ALERTS_TOKEN` are not needed for a system repo whose system has `Model.deploys` false. Load it with `gitops.find_app` + `model.load_dir`, never raising.
- `tokens.main`: in a system repo with nothing to deploy, print `nothing to deploy: <system> needs no deploy token` once before the other lines. The exit code does not change.

**Done when:** the AC-248.4 acceptance tests (no pin PR, no Argo wait, no smoke, the same release target, no `GITOPS_TOKEN` need or refusal) and the AC-248.3 token-check tests pass, and `devbox run test-fast` passes.

## t5 — Doctor and system status say nothing to deploy once; doctor reports a component no system lists

**Files:** scripts/cplat/doctor.py, scripts/cplat/status.py
**Covers:** AC-248.3, AC-248.7
**Goal:** in a library-only system repo, `/platform:doctor` and `/system:status` neither warn nor fail because of idle deploy parts, and each says `nothing to deploy` once. In a component repo that no system lists, the doctor warns with the fix, and its exit code does not change.

**Implementation notes:**
- `doctor.check_kube_envs`: when the system's `Model.deploys` is false, return the single OK `deploy` row of the contract instead of the `kube:<env>` rows.
- `doctor.check_gitops_token`: return `[]` when the repo's shape is a known non-deployable one (`shapecmd.route(repo)["deployable"]` false). This mirrors `ship.deploy_targets` without importing it.
- New `doctor.check_system_listing(repo)` for component shapes only (not `system`, `cluster-gitops` or `platform`). Without `gh`, no row. Use the link from `ship.gitops_apps`, with `systemrepo.read` + `systemrepo.lists`, and the rows exactly as in the contract. Add it to `_all_checks`. The status is WARN only, so the exit code stays as it is.
- `status`: when `Model.deploys` is false, print the `nothing to deploy` line and the components, skip every cluster read, and exit 0. `--json` carries `deploys: false`.

**Done when:** the AC-248.3 doctor and status tests and the AC-248.7 doctor tests (linked and listed, linked and unlisted, no link, unreadable, the exit code the same) pass, and `devbox run test-fast` passes.

## t6 — component new needs --system and lists the component; component add --system OWNER/REPO from anywhere; system new lists every component

**Files:** see the metadata (three modules and the existing tests that call `component new` or `component add`).
**Covers:** AC-248.1, AC-248.2, AC-248.7
**Goal:** `/component:new` refuses without `--system` and checks the system repo before it creates anything. It writes `.platform-app.yml` for every type and opens the one listing PR. `/component:add --system <owner>/<repo>` opens that PR from any directory, and lists libraries too. `/system:new` lists every component in its one PR.

**Implementation notes:**
- `newsvc`: in `build_parser`, the `--system` help names `<owner>/<repo>` (required), and the hidden `--in-system-new` flag is added. `resolve` raises the two input errors of the contract. `app` is set for every type, and `ignored_app` and its plan line are removed. `main` and `execute` follow this order: `systemrepo.check` (unless `--no-github` or `--in-system-new`), then render, commit and push as today, then `compose.add_remote`. On failure, emit the report and then the error + `fix:` line, and return 1. With `--no-github`, add the next step instead.
- `compose`: `--system` takes `OWNER/REPO`, and a value without `/` fails. With `--system`, the command runs in a `systemrepo.clone` unless `--repo-dir`'s origin is that slug, and `--pr` is implied. In `add`, read `.copier-answers.yml` first and resolve the shape. A library gets `{type, lang, repo}` and needs no topic, while a deployable shape still needs the `deployable-service` topic. Add `add_remote(system_slug, names) -> str`.
- `newapp`: pass `--in-system-new` to each component, compose all component names (not only the deployable ones), and with none deployable add `nothing to deploy: registered on no cluster` and drop the cluster-up and token steps.
- Existing tests that create components without `--system` (AC-214.2, AC-215.2, AC-217.2, AC-218.2, AC-221.2 and the others listed) now pass `--system <org>/<x>-gitops` with `--no-github`. The behaviour they test is unchanged.

**Done when:** the AC-248.1 (every row of the table), AC-248.2 and AC-248.7 (`component add --system` from another directory) acceptance tests pass, and `devbox run test-fast` passes.

## t7 — fleet update reports component repos that no system repo of the owner lists

**Files:** scripts/cplat/fleet.py
**Covers:** AC-248.7
**Goal:** `/platform:fleet update` for an owner adds one line per platform-stamped component repo that no system repo of that owner lists, with the fix. The exit code stays as it is.

**Implementation notes:**
- `process` records the canonical shape of each platform repo it reads, from `_src_path` through `shapes.copier_srcs` (internal key, removed before output). Only in owner mode, after the rows: the system repos (shape `system`) are read with `systemrepo.read`, which gives the listed slugs. The component repos (any other shape, except `cluster-gitops` and `platform`) that are not listed get their `.platform-app.yml` read through `_read` for the fix's system repo.
- Text: the `unlisted:` lines after the table. `--json`: the `unlisted` list. An unreadable system repo gives the "not checked for <owner>" line instead of that owner's lines. `code` is computed as today.
- This applies to `--dry-run` too. `--only` adds no unlisted lines.

**Done when:** the AC-248.7 fleet acceptance tests (listed, unlisted with and without a link, unreadable system repo, exit code the same, JSON) pass, and `devbox run test-fast` passes.
