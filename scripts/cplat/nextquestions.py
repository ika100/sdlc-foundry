"""`cplat next` questions (spec 192): the choices the session asks after it printed the screen, as pure functions of the state.

Public API:
- `build(state, *, shown_at, later, args, page, show=None, choose=None, attended=True) -> (questions, page)`: the
  questions of the shown group (design.md, Questions per group) cut to one page of at most four, and `{n, of, text}` of
  the page. `later` is the ids put off; `args` the call's other arguments to repeat (`--ascii`, `--judgement FILE`,
  `--repo-dir DIR`); `show="assumptions"` keeps the approve question, `show="details:<QID>"` that one question, both
  without their "Show" option; `choose="approve"` asks which spec to approve, two specs a page. `attended=False` (an
  unattended run) has no questions and no `record` argv.
- `actions(item) -> list[dict]`: what choosing the item's option does outside the machine, as `{what, target, undo}`.
- `action_map(state, later=()) -> dict`: item id and question id -> actions, the `actions` argument of
  `nextscreen.render`.

An option is `{id, label, recommended, description, steps, then, actions, cannot_undo, undo, record}`: `steps` (commands
to run) or `then` (argv of the next `cplat next` call) or neither (the option does nothing). The first option is the
recommended one. Question ids: `approve`, `triage`, `approve-one`, the item id of a stopped run, a
release, a promotion, a review or an approved spec to ship (#891), and `<item id>#<n>` for the n-th open question of a draft. A
source that could not be read adds no question (the screen names it). Nothing here does any I/O.

Spec 193 adds the questions `build`, `build-setup`, `watch` (progress) and `raise-budget` (`show="raise-budget:<N>"`), the
stop questions of `nextbuildquestions` (`show="log:<key>"` keeps the one of that stop without "Show the log"), the
Staging/Prod promote and "Collect more" for a release, and the optional `input` of an option (see `nextbuildquestions`).
"""
from __future__ import annotations

import re

import nextstate

PER_PAGE = 4
CHOOSE_PER_PAGE = 2
_REVERT = "(a revert pull request takes it back)"
_GREEN = {"passed", "passed-on-retry"}   # evidence.GREEN; nothing here imports I/O modules


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _number(spec_id: str) -> str:
    return spec_id.split("-", 1)[0].lstrip("0") or "0"


# ---------------- actions ----------------

def _where(item: dict) -> str:
    return str((item.get("object") or {}).get("repo") or item.get("cwd_repo") or "")


def _issue_ref(item: dict) -> int | None:
    m = re.search(r"gh issue edit (\d+) --remove-label needs-decision", item.get("command") or "")
    return int(m.group(1)) if m else (item.get("object") or {}).get("issue")


def actions(item: dict) -> list[dict]:
    """What the item's choice does outside the machine (design.md, Actions); `undo` is None when nothing takes it back."""
    kind, obj, command = item.get("kind"), item.get("object") or {}, item.get("command") or ""
    repo = _where(item)
    if kind == "build" or item.get("stop"):
        return _bq().actions(item)
    if kind == "approve":
        sid = (item.get("draft") or {}).get("spec") or obj.get("spec") or ""
        pr = obj.get("pr")
        return [{"what": "approval commit", "target": f"docs/specs/{sid}/ on feature/{sid}",
                 "undo": f'cplat spec set-status {sid} draft --reason "undo approval"'},
                {"what": "merge", "target": f"PR #{pr} into main" if pr else f"feature/{sid} into main", "undo": None}]
    if kind == "answer":
        sid, pr = (item.get("draft") or {}).get("spec") or obj.get("spec") or "", obj.get("pr")
        level = (re.match(r"/(\w+):", command) or [None, "component"])[1]
        return [{"what": "spec commit and push", "target": f"PR #{pr}" if pr else f"feature/{sid}",
                 "undo": f"/{level}:spec --amend {_number(sid)} <your new answer>"}]
    if kind == "ship" and command.startswith("/system:plan"):
        spec = obj.get("spec") or ""
        return [{"what": "plan commit and pull request", "target": f"{repo} docs/spec-{spec}",
                 "undo": f"gh pr close --delete-branch docs/spec-{spec} -R {repo}"}]
    if kind == "ship" and command.startswith("/system:ship"):
        return [{"what": "pull requests in the plan's repos", "target": f"the system of {repo}", "undo": None},
                {"what": "merge and deploy to dev", "target": f"the plan's repos and {repo}", "undo": None}]
    if kind == "ship":
        spec = obj.get("spec") or ""
        return [{"what": "push and pull request", "target": f"{repo} feature/{spec}",
                 "undo": f"gh pr close --delete-branch feature/{spec} -R {repo}"},
                {"what": "merge and deploy to dev", "target": f"{repo} main", "undo": None}]
    if kind in ("escalation", "stuck"):
        if re.match(r"/\w+:ship\b", command):
            spec = obj.get("spec") or command.rsplit(" ", 1)[-1]
            return [{"what": "push and pull request", "target": f"{repo} feature/{spec}",
                     "undo": f"gh pr close --delete-branch feature/{spec} -R {repo}"},
                    {"what": "merge and deploy to dev", "target": f"{repo} main", "undo": None}]
        m = re.match(r"/component:fix #(\d+)", command)
        if m:
            return [{"what": "pull request", "target": f"{repo}, a fix for #{m.group(1)}",
                     "undo": f"gh pr close <its number> -R {repo}"}]
        number = _issue_ref(item) if "--remove-label needs-decision" in command else None
        if number:
            return [{"what": "label removed", "target": f"{repo}#{number} needs-decision",
                     "undo": f"gh issue edit {number} -R {repo} --add-label needs-decision"}]
        return []
    if kind == "hold":
        key = (re.search(r"dispatch hold (\S+)", command) or [None, ""])[1]
        return [{"what": "hold cleared", "target": item.get("what") or "",
                 "undo": f'cplat dispatch hold {key} --reason "{item.get("reason") or ""}"'}]
    if kind == "follow-up":
        return [{"what": "merge", "target": f"follow-up PR {obj.get('url')}", "undo": None}]
    if kind == "spec-land":
        return [{"what": "merge", "target": f"spec PR {obj.get('url')}", "undo": None}]
    if kind == "triage":
        number = obj.get("issue")
        return [{"what": "labels and a comment", "target": f"{repo}#{number}",
                 "undo": f"/issue:triage {number} again routes it differently"}]
    if kind == "release":
        return [{"what": "release pull request and merge", "target": f"{repo} main", "undo": None},
                {"what": "tag", "target": "the next version", "undo": None},
                {"what": "GitHub release", "target": repo, "undo": None}]
    if kind == "promote":
        return [{"what": "promotion pull request and merge", "target": f"{_env(item)} of {obj.get('component')}",
                 "undo": (item.get("way_back") or {}).get("command")}]
    if kind == "review":
        return [{"what": "approve and merge", "target": f"{repo} PR #{obj.get('pr')}", "undo": None}]
    return []


def _cannot_text(a: dict) -> str:
    what, target = a["what"], a["target"]
    return {"merge": f"the merge of {target} {_REVERT}",
            "tag": "the tag and the published release", "GitHub release": "the tag and the published release",
            "merge and deploy to dev": "the merge and the deploy to dev",
            "release pull request and merge": f"the merge of the release pull request {_REVERT}",
            "promotion pull request and merge": f"the promotion to {target}",
            "approve and merge": f"the approval and the merge of {target}"}.get(what, f"{what} ({target})")


def _cannot(acts: list[dict], extra: list[str] | None = None) -> list[str]:
    out: list[str] = []
    for text in [*(_cannot_text(a) for a in acts if not a.get("undo")), *(extra or [])]:
        if text not in out:
            out.append(text)
    return out


# ---------------- ids, calls and refs ----------------

def _qid(item: dict, n: int | None = None) -> str:
    return item["id"] if n is None else f"{item['id']}#{n}"


def _ref(item: dict) -> str | None:
    obj = item.get("object") or {}
    if obj.get("spec"):
        return f"spec:{obj.get('repo')}:{obj['spec']}"
    return f"issue:{obj.get('repo')}:{obj['issue']}" if obj.get("issue") else None


def action_map(state: dict, later=()) -> dict[str, list[dict]]:
    """Item id and question id -> actions, for the assumptions and details sub-screens of `nextscreen.render`."""
    later, out = set(later), {}
    for item in state["items"]:
        if item["id"] in later:
            continue
        acts = actions(item)
        if item["kind"] == "build":
            setup = (state.get("build") or {}).get("setup") is not None
            acts = _bq().setup_actions(_where(item)) if setup else acts
            out["build-setup" if setup else "build"] = acts
        out[item["id"]] = acts
        if item["kind"] == "answer":
            for n, _ in enumerate((item.get("draft") or {}).get("questions") or [], 1):
                out[_qid(item, n)] = acts
        elif item["kind"] in ("approve", "triage"):
            for qid in ((item["kind"], "approve-one") if item["kind"] == "approve" else ("triage",)):
                out[qid] = out.get(qid, []) + acts
    return out


class _Ctx:
    """What every option of one `build` call shares: the time shown, the arguments to repeat and what is put off."""

    def __init__(self, shown_at: str, later, args, attended: bool) -> None:
        self.shown_at, self.later, self.args, self.attended = shown_at, list(later), list(args), attended

    def call(self, *extra: str, more_later=()) -> list[str]:
        ids = [*self.later, *(i for i in more_later if i not in self.later)]
        return ["cplat", "next", "--json", *self.args, *(a for i in ids for a in ("--later", i)), *extra]

    def record(self, option: str, refs: list[str]) -> list[str]:
        if not self.attended:
            return []
        return ["cplat", "next", "answer", "--shown-at", self.shown_at, "--option", option,
                *(a for r in refs for a in ("--item", r))]


def _option(ctx: _Ctx, oid: str, label: str, what: str, *, steps=None, then=None, acts=None, extra_cannot=None,
            refs=None, input=None, undo=None) -> dict:  # noqa: A002 - `input` is the contract's key
    """One option; `what` says what happens when it does not run commands; `refs` are the items its record names."""
    acts = acts or []
    cannot = _cannot(acts, extra_cannot)
    parts = [f"Cannot be undone: {'; '.join(nextstate.plain(c) for c in cannot)}."] if cannot else []
    parts.append(f"Runs {', '.join(steps)}" if steps else nextstate.plain(what))
    out = {"id": oid, "label": nextstate.plain(label), "recommended": False, "description": " ".join(parts),
           "steps": list(steps) if steps else None, "then": then, "actions": acts, "cannot_undo": cannot,
           "undo": [*[f"Undo: {a['undo']}" for a in acts if a.get("undo")], *(undo or [])],
           "record": ctx.record(oid, refs or [])}
    if input:
        out["input"] = input
    return out


def _question(qid: str, header: str, text: str, options: list[dict]) -> dict:
    options[0]["recommended"] = True
    return {"id": qid, "header": header[:12], "question": nextstate.plain(text), "options": options[:4]}


def _later(ctx: _Ctx, items: list[dict], label: str = "Later") -> dict:
    return _option(ctx, "later", label, "Puts it off for now; it stays in the list of what waits.",
                   then=ctx.call(more_later=[i["id"] for i in items]), refs=[r for i in items if (r := _ref(i))])


def _details(ctx: _Ctx, qid: str, refs: list[str]) -> dict:
    return _option(ctx, "show-details", "Show details", "Shows what this does, step by step, and how to take it back.",
                   then=ctx.call("--show", f"details:{qid}"), refs=refs)


# ---------------- questions per group ----------------

def _bq():
    """`nextbuildquestions`, imported late: it imports this module for the option helpers."""
    import nextbuildquestions
    return nextbuildquestions


def _token(ctx: _Ctx, item: dict) -> dict:
    import tokens
    obj = item.get("object") or {}
    holder = obj.get("repo")
    secret = tokens.canon(obj.get("secret"))
    text = (f"{item.get('reason')} in {holder}. Create a new token ({tokens.needs(secret, holder)}) and store it with "
            f"gh secret set {secret} -R {holder}. Check it again?")
    return _question(_qid(item), "Token", text, [
        _option(ctx, "check-again", "Check again", "", steps=[f"gh workflow run {obj.get('workflow')} -R {holder}"]),
        _later(ctx, [item])])


def _stopped(ctx: _Ctx, item: dict, log: bool = False) -> dict:
    if item.get("stop"):
        return _bq().stop(ctx, item, log)
    qid, acts, kind = _qid(item), actions(item), item["kind"]
    if kind == "budget":
        return _question(qid, "Budget", "The daily budget is reached. What now?",
                         [_option(ctx, "wait", "Wait for tomorrow", "Does nothing now; the work goes on when the budget is back."),
                          _later(ctx, [item])])
    if kind == "token":
        return _token(ctx, item)
    refs = [r] if (r := _ref(item)) else []
    if kind == "hold":           # spec 264: the caller's hold; clearing it lets the dispatcher pick the item up
        text = f"{item['what']} is held: {item.get('reason') or ''}. Clear the hold?"
        q = _question(qid, "Held", text, [
            _option(ctx, "clear-hold", "Clear the hold", "", steps=[item["command"]], acts=acts), _later(ctx, [item])])
        q["question"] = text        # the caller's reason as given, not through plain()
        return q
    if kind == "follow-up":      # spec 252: the background waiter ended without a merge; try again runs the same waiter
        return _question(qid, "Follow-up", f"{item['what']} {item['reason']}. Try again?", [
            _option(ctx, "try-again", "Try again", "", steps=[item["command"]], acts=acts),
            _details(ctx, qid, refs), _later(ctx, [item])])
    if kind == "spec-land":      # spec 254: the background land did not merge; land again in the foreground, then resume the ship
        return _question(qid, "Spec PR", f"{item['what']} {item['reason']}. Land it again and resume the ship?", [
            _option(ctx, "land-again", "Land again and resume", "", steps=[item["command"], item["resume"]], acts=acts),
            _details(ctx, qid, refs), _later(ctx, [item])])
    # #1236: a retry runs the item's own command; an item without one (a run with no spec id) offers none
    opts = [_option(ctx, "try-again", "Try again", "", steps=[item["command"]], acts=acts)] if item.get("command") else []
    if acts:
        opts.append(_details(ctx, qid, refs))
    opts.append(_later(ctx, [item]))
    ask = "Try again?" if item.get("command") else "What now?"
    if kind == "deploy":
        return _question(qid, "Dev", f"Dev does not run {item['what']}: {item.get('reason') or 'it was not deployed'}. {ask}", opts)
    return _question(qid, "Stopped", f"{item['what']} stopped: {item.get('reason') or 'it needs you'}. {ask}", opts)


def _answers(ctx: _Ctx, items: list[dict]) -> list[dict]:
    out, count = [], 0
    for item in items:
        d, acts = item["draft"], actions(item)
        refs = [r] if (r := _ref(item)) else []
        for n, q in enumerate(d.get("questions") or [], 1):
            count += 1
            qid, choices = _qid(item, n), list(q.get("options") or [])[:2]
            opts = []
            for i, answer in enumerate(choices):
                text = f"answers to open questions: {q['text']}: {answer}"
                opts.append(_option(ctx, f"answer-{i + 1}", answer, "",
                                    steps=[item["command"].replace("<answers>", text)], acts=acts, refs=refs))
            opts.append(_details(ctx, qid, refs))
            opts.append(_later(ctx, [item]))
            out.append(_question(qid, f"Question {count}", f"{q['text']} ({d['title']}, spec {_number(d['spec'])})", opts))
    return out


def _approve(ctx: _Ctx, items: list[dict], choose: bool = False) -> dict:
    refs = [r for i in items if (r := _ref(i))]
    acts = [a for i in items for a in actions(i)]
    if len(items) == 1:
        item = items[0]
        d = item["draft"]
        opts = [_option(ctx, "approve", "Approve", "", steps=[item["command"]], acts=acts, refs=refs),
                _option(ctx, "show-assumptions", "Show assumptions", "Shows the assumptions I made and what approving does.",
                        then=ctx.call("--show", "assumptions"), refs=refs),
                _later(ctx, items)]
        return _question("approve", "Approve", f"Approve the written spec {d['title']} (spec {_number(d['spec'])})?", opts)
    opts = [_option(ctx, "approve-all", f"Approve all {len(items)}", "", steps=[i["command"] for i in items], acts=acts, refs=refs),
            _option(ctx, "show-assumptions", "Show assumptions", "Shows the assumptions I made and what approving does.",
                    then=ctx.call("--show", "assumptions"), refs=refs),
            _option(ctx, "approve-only-one", "Approve only one", "Lets you pick one of the written specs.",
                    then=ctx.call("--choose", "approve"), refs=refs),
            _later(ctx, items)]
    return _question("approve", "Approve", f"Approve the {len(items)} written specs?", opts)


def _choose_approve(ctx: _Ctx, items: list[dict], page: int) -> tuple[list[dict], dict]:
    """The "Approve only one" question: two specs a page, oldest first."""
    pages = max(1, -(-len(items) // CHOOSE_PER_PAGE))
    n = min(max(1, page), pages)
    chunk = items[(n - 1) * CHOOSE_PER_PAGE:n * CHOOSE_PER_PAGE]
    opts = []
    for item in chunk:
        d = item["draft"]
        opts.append(_option(ctx, f"approve-{_number(d['spec'])}", f"{d['title']} (spec {_number(d['spec'])})", "",
                            steps=[item["command"]], acts=actions(item), refs=[r] if (r := _ref(item)) else []))
    opts.append(_details(ctx, "approve-one", [r for i in chunk if (r := _ref(i))]))
    if n < pages:
        opts.append(_option(ctx, "next-specs", "Next specs", "Shows the next written specs.",
                            then=ctx.call("--choose", "approve", "--page", str(n + 1))))
    else:
        opts.append(_later(ctx, items))
    return [_question("approve-one", "Which spec", "Which spec do you want to approve now?", opts)], _page(n, pages)


def _triage(ctx: _Ctx, items: list[dict]) -> dict:
    refs = [r for i in items if (r := _ref(i))]
    acts = [a for i in items for a in actions(i)]
    steps = [items[0]["command"]] if len(items) == 1 else ["/issue:triage"]
    text = f"Triage issue #{items[0]['object']['issue']} ({items[0]['what']})?" if len(items) == 1 \
        else f"Triage the {len(items)} new issues?"
    return _question("triage", "Triage", text, [
        _option(ctx, "triage", "Triage them", "", steps=steps, acts=acts, refs=refs),
        _details(ctx, "triage", refs), _later(ctx, items)])


def _env(item: dict) -> str:
    """`staging` or `prod`: the stage a promote item moves to."""
    env = (item.get("consequence") or {}).get("env")
    return env if env in ("staging", "prod") else "prod" if "--to prod" in (item.get("command") or "") else "staging"


def _release(ctx: _Ctx, item: dict) -> dict:
    qid, acts, kind = _qid(item), actions(item), item["kind"]
    extra = [w] if (w := (item.get("way_back") or {}).get("warning")) else []
    env = _env(item) if kind == "promote" else ""
    label, oid, header = {"release": ("Release now", "release-now", "Release"),
                          "promote": (f"Promote to {env.title()}", "promote", env.title()),
                          "review": ("Approve and merge", "approve-merge", "Review")}[kind]
    opts = [_option(ctx, oid, label, "", steps=[item["command"]], acts=acts, extra_cannot=extra),
            _details(ctx, qid, []), _later(ctx, [item], {"release": "Collect more", "promote": "Not now"}.get(kind, "Later"))]
    smoke = (item.get("consequence") or {}).get("staging_smoke") if env == "prod" else None
    unverified = smoke is not None and smoke not in _GREEN
    if unverified:     # #946: never call it verified without a green staging smoke, nor recommend promoting it
        opts = [_later(ctx, [item], "Hold it back"), {**opts[0], "label": "Promote to Prod anyway"}, opts[1]]
    staged = (f"{item['what']} has no green staging smoke result" if smoke == "none" else
              f"{item['what']} failed its staging smoke ({smoke})") if unverified else f"{item['what']} is verified in staging"
    text = {"release": f"{item.get('reason') or 'A release is ready'}. Release now?",
            "promote": f"{staged}. Promote it to prod{' anyway' if unverified else ''}?" if env == "prod" else
                       f"{item.get('reason') or item['what'] + ' can go to staging'}. Promote it to staging"
                       + (f" (run in {app})?" if (app := (item.get("consequence") or {}).get("app")) else "?"),
            "review": f"{item['what']} waits for your review. Approve and merge it?"}[kind]
    missing = (item.get("consequence") or {}).get("missing_backups") or [] if env == "prod" else []
    if missing:     # #861: prod's database has no backup: the backup comes first, the promotion stays the second choice
        dbs = ", ".join(b["resource"] for b in missing)
        steps = [f"/resource:backup {b['resource']} --env prod --to {b['to']} --schedule daily" for b in missing]
        opts.insert(0, _option(ctx, "backup-first", "Set the backup first", "", steps=steps,
                               acts=[{"what": "backup pull request", "target": f"{b['resource']} in prod",
                                      "undo": f"/resource:backup {b['resource']} --env prod --off"} for b in missing]))
        text = f"{staged}, and the prod database {dbs} has no backup. Set the backup first, then promote?" if unverified else \
            f"{staged}, but the prod database {dbs} has no backup. Set the backup first, then promote?"
    return _question(qid, header, text, opts)



def _ship(ctx: _Ctx, item: dict) -> dict:
    """An approved spec nothing builds yet (#891): ship it (plan, build, land), plan it only, or put it off. A system spec
    (#921) is planned first (`/system:plan`), then shipped or resumed (`/system:ship`)."""
    qid, acts, refs = _qid(item), actions(item), [r] if (r := _ref(item)) else []
    command = item["command"]
    if command.startswith("/system:plan"):
        oid, label, text = "plan", "Plan it", f"{item['what']} is approved. Split it into a plan per repo now?"
    elif command.startswith("/system:ship"):
        resume = bool(item.get("resume"))
        oid, label = "ship", "Resume it" if resume else "Ship it"
        text = (f"The system ship of {item['what']} stopped. Resume it?" if resume
                else f"{item['what']} is approved and planned. Ship it across its repos now?")
    else:
        oid, label, text = "ship", "Ship it", f"{item['what']} is approved. Plan, build and land it now?"
    opts = [_option(ctx, oid, label, "", steps=[command], acts=acts, refs=refs)]
    if item.get("plan_command"):
        opts.append(_option(ctx, "plan", "Plan only", "", steps=[item["plan_command"]], refs=refs))
    opts += [_details(ctx, qid, refs), _later(ctx, [item])]
    return _question(qid, "Ship", text, opts)


def _all(state: dict, ctx: _Ctx, group: str | None, shown: list[dict], log: bool = False) -> list[dict]:
    qs: list[dict] = []
    if group == "stopped":
        qs += [_stopped(ctx, i, log) for i in shown]
    elif group == "build":
        qs += [_bq().build(ctx, i, state.get("build") or {}) for i in shown if i["kind"] == "build"]
    elif group is None and (state.get("build") or {}).get("running"):
        qs.append(_bq().watch(ctx, state["build"]))
    elif group == "ship":
        qs += [_ship(ctx, i) for i in shown]
    elif group == "specs":
        qs += _answers(ctx, [i for i in shown if i["kind"] == "answer"])
        drafts = [i for i in shown if i["kind"] == "approve"]
        if drafts:
            qs.append(_approve(ctx, drafts))
    elif group == "issues":
        qs.append(_triage(ctx, shown))
    elif group == "release":
        qs += [_release(ctx, i) for i in shown]
    # A source that failed or timed out is a note on the screen, never a question of its own: a "Try again" round cost
    # minutes when GitHub was slow, while the questions of what could be read stay as they are (j41).
    return qs


def _page(n: int, of: int) -> dict:
    return {"n": n, "of": of, "text": f"page {n} of {of}" if of > 1 else ""}


def build(state: dict, *, shown_at: str, later=(), args=(), page: int = 1, show: str | None = None,
          choose: str | None = None, attended: bool = True) -> tuple[list[dict], dict]:
    """The questions of one page and the page (see the module docstring)."""
    if not attended:
        return [], _page(1, 1)
    ctx = _Ctx(shown_at, later, args, attended)
    group, shown, _also, _count = nextstate.groups(state, later)
    if choose == "approve":
        waiting = [i for i in state["items"] if i["id"] not in set(ctx.later) and i["kind"] == "approve"]
        if waiting:
            return _choose_approve(ctx, waiting, page)
    if (show or "").startswith("raise-budget:") and state.get("build"):
        return [_bq().raise_budget(ctx, state["build"], show.split(":", 1)[1])], _page(1, 1)
    is_log = (show or "").startswith("log:")
    questions = _all(state, ctx, group, shown, is_log)
    if is_log:
        ids = {i["id"] for i in shown if (i.get("stop") or {}).get("key") == show.split(":", 1)[1]}
        return [q for q in questions if q["id"] in ids], _page(1, 1)
    if show:
        wanted = "approve" if show == "assumptions" else show.split(":", 1)[-1]
        questions = [q for q in questions if q["id"] == wanted]
        for q in questions:
            q["options"] = [o for o in q["options"] if o["id"] not in ("show-assumptions", "show-details")]
        return questions, _page(1, 1)
    of = max(1, -(-len(questions) // PER_PAGE))
    n = min(max(1, page), of)
    return questions[(n - 1) * PER_PAGE:n * PER_PAGE], _page(n, of)
