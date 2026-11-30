"""#1167: `cplat next` said "Nothing is waiting for you ... You can walk away" while the prod promotion pull request was open
and waited for the person's review and merge. An open prod promotion PR is now the person's item: what it pins, its CI and gate
evidence, its link and the merge command; the promote item it already opened is not offered a second time.

Seams: `needs.gh` (faked GitHub answers), the pure `nextscreen.render`, `nextbuild.promote_item`."""
import json

import needs
import nextbuild
import nextscreen
import nextstate

SLUG = "acme/shop-gitops"
BODY = ("- api: `v0.1.0`\n- web: `v0.1.0`\n\n**Production promotion — review carefully.**\n\n## Evidence\n\n"
        "api v0.1.0: staging smoke green")
PRS = [{"number": 17, "title": "chore(promote): api web staging→prod", "url": f"https://github.com/{SLUG}/pull/17",
        "headRefName": "promote/api-web-prod", "createdAt": "2026-11-30T11:00:00Z", "body": BODY, "isDraft": False},
       {"number": 16, "title": "chore(promote): api dev→staging", "url": f"https://github.com/{SLUG}/pull/16",
        "headRefName": "promote/api-staging", "createdAt": "2026-11-30T10:00:00Z", "body": "- api: `sha-1234567`", "isDraft": False},
       {"number": 15, "title": "chore(restore): discard", "url": f"https://github.com/{SLUG}/pull/15",
        "headRefName": "restore/postgres-prod-discard", "createdAt": "2026-11-30T09:00:00Z", "body": "", "isDraft": False}]


def fake_gh(monkeypatch, prs=PRS, checks=({"status": "COMPLETED", "conclusion": "SUCCESS"},)):
    calls = []

    def gh(args):
        calls.append(args)
        if args[:2] == ["pr", "list"]:
            return json.dumps(prs)
        if args[:2] == ["pr", "view"]:
            return json.dumps({"state": "OPEN", "statusCheckRollup": list(checks)})
        return "[]"
    monkeypatch.setattr(needs, "gh", gh)
    return calls


def test_an_open_prod_promotion_pr_is_the_persons_item(monkeypatch):
    calls = fake_gh(monkeypatch)
    [item] = needs.open_promotions(SLUG)
    assert item["kind"] == "review" and item["stage"] == "Prod" and item["id"] == f"review:{SLUG}#17"
    assert item["object"]["url"] == PRS[0]["url"] and item["object"]["pr"] == 17
    assert item["command"] == f"gh pr merge 17 -R {SLUG} --squash --delete-branch" and item["cwd_repo"] == SLUG
    cons = item["consequence"]
    assert cons["pins"] == {"api": "v0.1.0", "web": "v0.1.0"} and cons["ci"] == "passed" and cons["evidence"] is True
    assert all(c[0] == "pr" and c[1] in ("list", "view") for c in calls), "read-only"


def test_a_draft_or_closed_promotion_pr_waits_for_nobody(monkeypatch):
    fake_gh(monkeypatch, prs=[{**PRS[0], "isDraft": True}])
    assert needs.open_promotions(SLUG) == []
    assert needs.open_promotions(None) == []


def test_the_promote_item_the_open_pr_already_carries_is_not_offered_again(monkeypatch):
    fake_gh(monkeypatch)
    opened = needs.open_promotions(SLUG)
    promote = {"id": "promote:api:v0.1.0", "kind": "promote", "object": needs._obj("release", "acme/api", component="api", version="v0.1.0")}
    other = {"id": "promote:api:v0.2.0", "kind": "promote", "object": needs._obj("release", "acme/api", component="api", version="v0.2.0")}
    assert needs._without_opened([promote, other], opened) == [other]
    assert needs.pinned_by(opened, "web", "0.1.0") is opened[0]


def state_with(items):
    for i in items:
        i["group"] = nextstate.GROUP_OF[i["kind"]]
        i["what"] = nextstate.what(i)
    return {"repo": SLUG, "shape": "gitops-app", "system": "shop", "items": items, "running": [], "slots": None, "parked": 0,
            "channels": None, "estimates": {}, "abandoned": False, "build": None, "unavailable": []}


def test_the_screen_lists_the_pr_with_its_link_and_next_step_instead_of_walk_away(monkeypatch):
    fake_gh(monkeypatch)
    doc = nextscreen.render(state_with(needs.open_promotions(SLUG)))
    text = " ".join(doc["screen"].split())                 # the screen wraps long lines
    assert doc["waiting"]["items"] == [f"review:{SLUG}#17"]
    assert "Nothing is waiting for you" not in text and "walk away" not in text
    assert "api 0.1.0, web 0.1.0" in text and "PR #17" in text and "waits for your review and merge" in text
    assert PRS[0]["url"] in text and f"gh pr merge 17 -R {SLUG}" in text and "CI green" in text
    assert "Your part: review the prod promotion PR and merge it." in text


def test_a_component_repo_shows_the_open_pr_instead_of_a_new_promotion(monkeypatch):
    fake_gh(monkeypatch)
    [opened] = needs.open_promotions(SLUG)
    deploy = {"component": "api", "step": "prod", "version": "v0.1.0", "app": SLUG, "open_pr": opened}
    item = nextbuild.promote_item("acme/api", deploy, "2026-11-30T12:00:00Z")
    assert item["id"] == opened["id"] and item["kind"] == "review" and "/instance:promote" not in item["command"]
    assert nextbuild.promote_item("acme/api", {**deploy, "open_pr": None}, "x")["command"].startswith("/instance:promote api --to prod")
