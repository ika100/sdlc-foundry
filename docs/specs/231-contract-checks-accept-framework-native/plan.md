---
spec_id: 231-contract-checks-accept-framework-native
shape: platform
spec_hash: 70056af4892a
summary: "Contract errors in the provider's native shape (optional body.rule, per-rule code) and a per-web-repo shown mode, in plan-check, both engines, the copy and the pin check"
tasks:
  - id: t1
    title: "Test requirements: fastapi and httpx for the FastAPI provider test"
    files: [requirements-test.txt]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "plan-check: optional body.rule, rule code, errors.shown, #985 respects fixed, slice carries the mode"
    files: [templates/gitops-app/scripts/plan.py, tests/cplat/test_110_plan_check.py]
    covers: [AC-231.1, AC-231.5, AC-231.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: "Pin check and copy section: code and shown mode"
    files: [templates/gitops-app/scripts/check-contract-pins.py, scripts/cplat/contract_copy.py]
    covers: [AC-231.6, AC-231.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: "Provider engine: rule key optional, code before rule id"
    files: [templates/service-python/scripts/contract_pytest.py, templates/service-python/CLAUDE.md]
    covers: [AC-231.2, AC-231.3, AC-231.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: "Consumer engine: code under the rule key, shown: fixed mode"
    files: [templates/web-nextjs/lib/contract/engine.ts, templates/web-nextjs/CLAUDE.md.jinja]
    covers: [AC-231.4, AC-231.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: "Planner and plan format docs, changelog fragment, system plugin version"
    files: [plugins/system/agents/planner.md, docs/rules/plugins/system/agents/planner.yml, docs/adr/011-multi-repo-plan-format.md, docs/changelog.d/231-contract-checks-accept-framework-native.fixed.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-231.8]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 231 Contract checks accept framework-native 422 shape

The contract (plan keys, findings, copy, engine behaviour, failure texts) is [design.md](design.md). Levels: t1, t2, t5,
t6 → t3, t4.

## t1 — Test requirements: fastapi and httpx for the FastAPI provider test

**Files:** requirements-test.txt (and its source requirements-test.in, which the plan check does not know as a dependency file)
**Covers:** none (a manifest-only task)
**Goal:** the acceptance test of AC-231.3 runs the provider engine against a real FastAPI app with the default error handler, so the platform's test environment needs FastAPI and the HTTP client its TestClient uses.

**Implementation notes:**
- Add `fastapi` and `httpx` to `requirements-test.in`. Use bounds that match the service-python template (`fastapi>=0.115`, which pulls in `pydantic>=2.9`), so that the codes are the ones the template's Pydantic emits (A5).
- Regenerate the lock file with the command in the header of `requirements-test.txt` (`uv pip compile --universal requirements-test.in -o requirements-test.txt`), and keep it universal.
- Check that `scripts/check-pins.py` stays green.

**Done when:** `uv run --with-requirements requirements-test.txt python -c "import fastapi, httpx"` succeeds, and `devbox run test-fast` is green.

## t2 — plan-check: optional body.rule, rule code, errors.shown, #985 respects fixed, slice carries the mode

**Files:** templates/gitops-app/scripts/plan.py, tests/cplat/test_110_plan_check.py
**Covers:** AC-231.1, AC-231.5, AC-231.6
**Goal:** plan-check accepts the framework-native errors block and validates the new keys. The #985 refusal lets a `shown: fixed` repo pass and names both ways out. `plan.py contract` writes each repo's codes and mode into its slice.

**Implementation notes:**
- `parse_errors`: require `body.field` and `body.message`. `body.rule` is optional, but when present it must be a non-empty string. Validate the shape and values of `shown` (messages in design, "plan-check findings"). Update `NO_ERRORS_BLOCK`.
- `parse_rules`: validate `code` when present (a non-empty string or a whole number).
- `contract_findings`: refuse a rule with `code` when the block has no `body.rule`. Refuse a `shown` repo that is not a plan repo, or that consumes no rule. The per-rule missing-status error stays.
- Add `shown_mode(block, repo_id)`.
- `repo_slice`: the errors block loses the `shown` mapping. When the plan names `repo_id` under `shown`, the block gets `"shown": <mode>`. Rules keep `code` as written.
- `check_shown_message`: skip a consumer whose `shown_mode` is `fixed`. Reword the message to the design's text (it keeps "show the provider's `<key>` at the field", "or change the contract", "AC-110.7" and `(#985)`, so `tests/cplat/test_985_shown_message.py` passes unchanged). Update the comment block above `TESTED_CONSUMERS`.
- `tests/cplat/test_110_plan_check.py`: drop the `body.rule` case from the parametrize of the superseded AC-110.2. Spec 231 makes that key optional, and no other task edits this file.

**Done when:** the acceptance tests of AC-231.1 and AC-231.5, and the slice part of AC-231.6, pass. `tests/cplat/test_110_*`, `test_985_shown_message.py` and `scripts/test-plan.sh` stay green.

## t3 — Pin check and copy section: code and shown mode

**Files:** templates/gitops-app/scripts/check-contract-pins.py, scripts/cplat/contract_copy.py
**Covers:** AC-231.6, AC-231.7
**Goal:** a pinned copy whose rule code or message mode differs from the plan fails the pin check, naming the service, the rule id (or `errors`) and both values. A pre-231 copy still matches a plan that states neither.

**Implementation notes:**
- Add `code` to `RULE_ATTRS`.
- `differences(rules, block, doc, repo_id)`: also compare `plan.shown_mode(block, repo_id)` with `doc["errors"].get("shown", "provider")`, as `("errors", "errors.shown=<a>", "errors.shown=<b>")`. Pass `rid` from `check()`.
- `contract_copy.section`: list only the body keys present (no `rule` when absent). Add a `Code` column when any rule has one. Add one sentence for the mode: the provider's message at the field, or (for `fixed`) the repo's own message at the field.
- The JSON copy itself needs no change in `contract_copy.write` (it writes the slice t2 produces).

**Done when:** the pin-check and copy parts of AC-231.6, and the pin side of AC-231.7, pass. `tests/cplat/test_110_pins.py` and `tests/cplat/test_110_copy.py` stay green.

## t4 — Provider engine: rule key optional, code before rule id

**Files:** templates/service-python/scripts/contract_pytest.py, templates/service-python/CLAUDE.md
**Covers:** AC-231.2, AC-231.3, AC-231.7
**Goal:** a FastAPI service that enforces the rules through its request model alone, with the default error handler, passes the provider check against the native errors block. An old copy passes and fails exactly as before.

**Implementation notes:**
- `_is_rejection`: compare the rule key only when `errors.body.rule` is set, with `rule.get("code", rule["id"])` as the expected value. Field and message matching stay as they are (`_names` already accepts `["body", "title"]`).
- `check_case`: build the expected text from the design, without the rule part when there is no `body.rule`.
- Update the module docstring.
- `CLAUDE.md` "Contract check": one sentence saying that the default FastAPI 422 passes when the plan states the native block with codes.

**Done when:** the acceptance tests of AC-231.2 and AC-231.3 (real FastAPI app, from t1's requirements), and the provider part of AC-231.7, pass. `tests/cplat/test_110_provider.py` stays green.

## t5 — Consumer engine: code under the rule key, shown: fixed mode

**Files:** templates/web-nextjs/lib/contract/engine.ts, templates/web-nextjs/CLAUDE.md.jinja
**Covers:** AC-231.4, AC-231.7
**Goal:** with `shown: fixed` in its copy, a web repo passes when any non-empty message lands at the rule's field. With the default mode the provider's message must land there. Old copies give the same cases and results.

**Implementation notes:**
- `Rule` gains `code?: string | number`, and `Errors` gains `shown?: "provider" | "fixed"`. `body.rule` becomes optional in the type.
- `responseCase`: put the rule key in the item only when `keys.rule` is set, with the value `rule.code ?? rule.id`. Choose the pass condition and the failure text by mode, as in the design.
- Keep the engine plain, erasable TypeScript (node runs it directly; `tests/cplat/fixtures/contract_runner_110.mjs`).
- `CLAUDE.md.jinja` "Contract check": explain `shown: fixed`, and that the adapter maps a field named as a path (`["body","title"]`) by its last parts.

**Done when:** the acceptance tests of AC-231.4 and the consumer part of AC-231.7 pass. `tests/cplat/test_110_consumer.py` stays green.

## t6 — Planner and plan format docs, changelog fragment, system plugin version

**Files:** plugins/system/agents/planner.md, docs/rules/plugins/system/agents/planner.yml, docs/adr/011-multi-repo-plan-format.md, docs/changelog.d/231-contract-checks-accept-framework-native.fixed.md, plugins/system/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-231.8
**Goal:** the planner and the format docs show the FastAPI-native block as the service-python example, say that `body.rule` and `code:` are optional, and show `shown: fixed` for a web repo that keeps its own messages.

**Implementation notes:**
- `planner.md` step 8 template:
  - Give the rules example a `code:` per rule (`string_too_long`, `missing`, `literal_error`).
  - Make the `errors:` block the design's FastAPI-native one, written compactly (`body: {list: detail, field: loc, rule: type, message: msg}`), with a short comment for the optional keys and `shown: {todo-web: fixed}`.
  - Step 5 gets at most one clause about it.
  - The prompt may not grow (docs/rules/README.md, rule 6). Compact the block to pay for the added keys, and write statements, not new rule sentences. If a rule sentence is unavoidable, add its entry to `planner.yml`.
  - Run `cplat platform rules check --only plugins/system/agents/planner.md`.
- Keep the first `errors:` block of both files parseable, with `body.field`, `body.rule` and `body.message`, and its rules consumed by `todo-web`. `tests/cplat/test_110_prompts.py` runs the example through plan-check.
- ADR-011: add "Amendment (spec 231)" with the FastAPI-native block, the code table of the design, the optional `body.rule` and `code:`, and `shown`.
- Changelog fragment (`fixed`): one entry for the native 422 shape and `shown: fixed` (#1046, #985). Bump the system plugin version as a patch in `plugin.json` and `marketplace.json`.

**Done when:** the acceptance tests of AC-231.8 pass, `tests/cplat/test_110_prompts.py` stays green, and `cplat platform rules check` and `cplat platform pr-check` (fragment, plugin versions) pass.
