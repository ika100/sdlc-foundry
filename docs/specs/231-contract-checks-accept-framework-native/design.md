# Design — 231 Contract checks accept framework-native 422 shape

## Decisions

- The plan states each repo's message mode as one key in the errors block, `errors.shown: {<repo-id>: provider|fixed}`, so a product states it once (A3). Each repo's copy carries only its own mode, as the string `errors.shown`, so the consumer engine does not need to know its repo id.
- A copy gets `errors.shown` only when the plan names that repo under `shown`. A missing key means `provider` everywhere: in the consumer engine, in the pin check and in plan-check. Copies written before this spec therefore behave as before, and the pin check sees no difference between "not stated" and an old copy (AC-231.7).
- A rule's `code:` is a plain rule attribute. `resolved()` and `repo_slice()` copy it into the slice without special handling, and the pin check compares it like `status` (AC-231.6). A code is a non-empty string or a whole number, because some frameworks use numeric codes.
- `body.rule` matching: when the block states `body.rule`, the expected value is the rule's `code:`, else its id. Without `body.rule` nothing is compared on the rule key. Both engines (provider and consumer) apply the same rule, so they cannot drift.
- The consumer response case still names the field as the plain dotted name (`"title"`), not as a framework path (`["body","title"]`), so old copies give the same cases (AC-231.7). The web-nextjs guide tells the adapter to map a field path whose end is the field, the same matching the provider check uses. Changing the fed shape would be its own spec.
- The #985 refusal stays a prose match. It skips a repo whose plan mode is `fixed`, and its message now names both ways out. It keeps the substrings the #985 tests read: "show the provider's `<message>` at the field", "or change the contract", "AC-110.7".
- AC-231.3 is proven against a real FastAPI app with the default handler. The platform test environment gets `fastapi` and `httpx` (needed by TestClient) as pinned test requirements. A hand-written JSON imitation would not prove what Pydantic emits (A5).
- No new ADR. The format change is an amendment section in ADR-011 ("Amendment (spec 231)"), like spec 110's, because ADR-011 is where the plan format lives and ADR-118's decision (the rules live in the plan contract) is unchanged.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `templates/gitops-app/scripts/plan.py` | `parse_errors`: `body.rule` optional, `shown` validated; `parse_rules`: `code`; `contract_findings`: code-without-`body.rule`, `shown` repos; `shown_mode()`; `repo_slice` writes the repo's mode; `check_shown_message` respects `fixed` | changed |
| `templates/gitops-app/scripts/check-contract-pins.py` | compares `code` and the repo's `shown` mode | changed |
| `scripts/cplat/contract_copy.py` | `### Contract rules` section: Code column, optional rule key, message mode | changed |
| `templates/service-python/scripts/contract_pytest.py` | `_is_rejection` / expected text: rule key optional, `code` before id | changed |
| `templates/web-nextjs/lib/contract/engine.ts` | `responseCase`: code under the rule key, `shown: fixed` mode | changed |
| `plugins/system/agents/planner.md`, `docs/adr/011-multi-repo-plan-format.md` | FastAPI-native example, optional `body.rule` / `code:`, `shown: fixed` | changed |

## Contract

### Plan format (`## Contract` of a product plan)

```yaml
rules:
  - id: title-max
    endpoint: POST /todos
    field: title
    kind: max_length
    value: 200
    code: string_too_long        # optional: the value the provider puts under body.rule for this rule
    provider: todo-api
    consumers: [todo-web]
```

```yaml
errors:
  status: 422                    # 400-599; a rule may override with its own status
  body:
    list: detail                 # optional: omit for one error object
    field: loc                   # required
    rule: type                   # optional (AC-231.1)
    message: msg                 # required
  unlisted:
    message: "Something went wrong. Please try again."   # required
  shown:                         # optional; per consuming repo: provider (default) | fixed
    todo-web: fixed
```

The FastAPI codes for the template's Pydantic 2 (AC-231.3): `max_length` → `string_too_long`, `min_length` → `string_too_short`, `required` → `missing`, `allowed` → `literal_error`, `min_value` → `greater_than_equal`, `max_value` → `less_than_equal`.

### plan-check findings (new or changed lines; every one is an error of `plan.py validate`)

| Condition | Message |
|---|---|
| no yaml block | `### Errors has no yaml block with \`errors:\`: state the status code, the body fields (field, message; rule optional) and \`unlisted.message\` (spec 110)` |
| `body.field` / `body.message` missing | `### Errors: \`body.<k>\` is missing` (unchanged) |
| `body.rule` present but not a non-empty string | `### Errors: \`body.rule\` must be a non-empty string` |
| `code` not a non-empty string or whole number | `rule <id>: code must be a non-empty string or a whole number` |
| `code` while the block has no `body.rule` | `rule <id>: \`code:\` needs \`body.rule\` in \`### Errors\` (the key the provider puts the code under) (spec 231)` |
| `shown` not a mapping | `### Errors: \`shown\` must map repo ids to provider or fixed` |
| `shown` value not `provider`/`fixed` | `### Errors: shown for <repo>: '<v>' must be provider or fixed` |
| `shown` names an unknown repo | `### Errors: shown names '<repo>', which is not a repo of this plan` |
| `shown` names a repo in no rule's consumers | `### Errors: shown names '<repo>', which consumes no rule` |
| missing status per rule | unchanged (`rule <id>: no status code for a violation: …`) |

The #985 refusal (AC-231.5), for a `web-nextjs` consumer whose mode is not `fixed`:

```
repo <rid>: <where> holds the provider's error message back from the field ("<clause>"), but <rid> consumes rule <ids> and
its contract test (web-nextjs lib/contract/engine.ts, the response case of AC-110.7 and AC-231.4) answers `<status>` with
`errors.body.<message>` and expects that message at the field: show the provider's `<message>` at the field (the board may
still check before sending), or change the contract: state `shown: {<rid>: fixed}` under `errors:` in `### Errors` (#985)
```

### Helper

`plan.shown_mode(block: dict | None, repo_id: str) -> str`: `block["shown"][repo_id]` when stated, else `"provider"`.

### Repo copy `contract/<plan_id>.json` (`plan.py contract <plan> <repo-id>`)

As before, plus: each rule keeps its `code` when the plan states one, and `errors` is the plan's block without the `shown` mapping. When the plan names this repo under `shown`, the block has `"shown": "<mode>"` (a string). Example for `todo-web`:

```json
{"errors": {"status": 422, "body": {"list": "detail", "field": "loc", "rule": "type", "message": "msg"},
            "unlisted": {"message": "Something went wrong. Please try again."}, "shown": "fixed"},
 "rules": [{"id": "title-max", "code": "string_too_long", "role": "consumer", "...": "..."}], "...": "..."}
```

### Provider check (service-python, AC-231.2, AC-231.7)

A rejection matches when status = rule status, and one entry (of `body[list]`, or the body itself) has:
- the field key naming the field (equal, or a list whose tail equals the dotted parts),
- a non-empty string under the message key,
- and, only when `errors.body.rule` is set, `entry[body.rule] == rule.get("code", rule["id"])`.

Failure text (the rule part appears only with `body.rule`):
`contract <plan> rule <id> field <f>: <case> (<value>) on <endpoint>: expected rejected <status> with <field-key>=<f>[ <rule-key>=<code|id>] and a message, got <status> <body ≤200 chars>`.

### Consumer check (web-nextjs, AC-231.4, AC-231.7)

`responseCase` feeds `{[field-key]: rule.field, [rule-key]: rule.code ?? rule.id (only when body.rule is set), [message-key]: "<id> violated (contract check)"}`, wrapped in `{[list]: [item]}` when `list` is set, with the rule's status.
- `errors.shown` absent or `provider`: passes when `fields[rule.field] === message`.
- `errors.shown === "fixed"`: passes when `fields[rule.field]` is a string with non-whitespace content.
- Failure text: `contract <plan> rule <id> field <f>: response <status>: expected <"<message>" | a non-empty message (shown: fixed)> at <f>, got <JSON of what is shown>`.
- `unlistedCase` is unchanged: form message equals `unlisted.message` and no field message.

### Pin check (gitops-app, AC-231.6)

`RULE_ATTRS` gains `code`. In addition, for the component's repo id, `shown_mode(plan block, rid)` is compared with `doc.errors.shown` (default `provider`); a difference prints
`ERROR: <component>: plan <plan_id> rule errors: plan errors.shown=<plan mode>, pinned <repo>@<ref> errors.shown=<pinned mode>`.
A code difference prints the existing per-attribute line with `code=…`.
