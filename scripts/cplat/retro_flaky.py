"""The retro section "Flaky tests" (spec 238, AC-238.7): the tests the ci reran, how many were reported `flaky` or `failed`, the flaky share,
the quarantined tests at the week end and the most often flaky tests, for the covered week and the week before. `fetch` is the one seam to
GitHub; it raises `FlakyError` with the reason."""
from __future__ import annotations

import datetime
import json
import re
import tempfile
from pathlib import Path

import citests
import retro_github
import retro_report

ARTIFACT = "cplat-ci-reruns"
TOP = 5
_FILE = "reruns.json"
_SIG = re.compile(r"^Signature: (flaky:[0-9a-f]{16})$", re.MULTILINE)


class FlakyError(Exception):
    """Data that cannot be read; the message is the reason shown in the retro."""


def _gh(args: list[str]) -> str:
    code, out, err = retro_github.gh(args, timeout=120.0)
    if code != 0:
        raise FlakyError((err or out).strip().splitlines()[0] if (err or out).strip() else f"gh exited with {code}")
    return out


def _pages(text: str) -> list:
    """`gh api --paginate` prints one JSON document per page, back to back."""
    dec, i, pages = json.JSONDecoder(), 0, []
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        obj, i = dec.raw_decode(text, i)
        pages.append(obj)
    return pages


def fetch(repo: str, since: datetime.date) -> dict:
    try:
        text = _gh(["api", "--paginate", f"repos/{repo}/actions/artifacts?name={ARTIFACT}&per_page=100"])
        found: dict[str, str] = {}
        for page in _pages(text):
            for a in page.get("artifacts", []):
                run = a.get("workflow_run") or {}
                created = str(a.get("created_at") or "")
                if a.get("name") != ARTIFACT or a.get("expired") or datetime.date.fromisoformat(created[:10]) < since:
                    continue
                found[str(run.get("id"))] = created
        runs = []
        for run_id, created in sorted(found.items()):
            with tempfile.TemporaryDirectory(prefix="ci-reruns-") as tmp:
                _gh(["run", "download", run_id, "-R", repo, "-n", ARTIFACT, "-D", tmp])
                runs.append({"run_id": run_id, "created_at": created, "data": json.loads((Path(tmp) / _FILE).read_text(encoding="utf-8"))})
        ci_runs: dict[str, int] = {}
        for monday in (since, since + datetime.timedelta(days=7)):
            sunday = monday + datetime.timedelta(days=6)
            out = _gh(["api", f"repos/{repo}/actions/workflows/ci.yml/runs?created={monday.isoformat()}..{sunday.isoformat()}&per_page=1"])
            ci_runs[retro_report._week_str(monday)] = int(json.loads(out).get("total_count") or 0)
        issues = []
        for page in _pages(_gh(["api", "--paginate", f"repos/{repo}/issues?labels=flaky&state=all&per_page=100"])):
            for i in page:
                issues.append({k: i.get(k) for k in ("number", "state", "created_at", "closed_at", "body")})
        return {"runs": runs, "ci_runs": ci_runs, "issues": issues}
    except FlakyError:
        raise
    except (ValueError, OSError, AttributeError, TypeError) as e:
        raise FlakyError(f"{type(e).__name__}: {e}") from None


REAL_FETCH = fetch


def _week_of(created: str) -> str | None:
    try:
        return retro_report._week_str(datetime.datetime.fromisoformat(created.replace("Z", "+00:00")).date())
    except (ValueError, AttributeError):
        return None


def _when(v) -> datetime.datetime | None:
    try:
        return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def _reruns(runs: list[dict], week: str) -> list[dict]:
    out = []
    for r in runs:
        if _week_of(str(r.get("created_at") or "")) != week:
            continue
        d = r.get("data")
        for x in (d.get("reruns") if isinstance(d, dict) else None) or []:
            if isinstance(x, dict) and isinstance(x.get("id"), str) and x.get("result") in ("flaky", "failed"):
                out.append(x)
    return out


def _quarantined(issues: list[dict], end: datetime.datetime) -> int:
    n = 0
    for i in issues:
        created, closed = _when(i.get("created_at")), i.get("closed_at")
        if not _SIG.search(str(i.get("body") or "")) or created is None or created >= end:
            continue
        if closed is None or (_when(closed) or end) >= end:
            n += 1
    return n


def _issue_of(test_id: str, issues: list[dict]) -> int | None:
    sig = citests.signature(test_id)
    mine = [i for i in issues if (m := _SIG.search(str(i.get("body") or ""))) and m.group(1) == sig]
    opened = sorted(i["number"] for i in mine if i.get("state") == "open")
    if opened:
        return opened[0]
    closed = sorted((i["number"] for i in mine), reverse=True)
    return closed[0] if closed else None


def section(week: str, data: dict) -> dict:
    cur, prev = week, retro_report.previous_week(week)
    runs, ci_runs, issues = data.get("runs") or [], data.get("ci_runs") or {}, data.get("issues") or []
    weeks = []
    for w in (cur, prev):
        n = int(ci_runs.get(w) or 0)
        if not n:
            weeks.append({"week": w, "ci_runs": 0})
            continue
        rr = _reruns(runs, w)
        flaky = sum(1 for x in rr if x["result"] == "flaky")
        weeks.append({"week": w, "ci_runs": n, "rerun": len(rr), "flaky": flaky, "failed": len(rr) - flaky,
                      "flaky_share": round(flaky / len(rr), 3) if rr else None,
                      "quarantined_end": _quarantined(issues, retro_report.week_bounds(w)[1])})
    counts: dict[str, int] = {}
    before: dict[str, int] = {}
    for x in _reruns(runs, cur):
        if x["result"] == "flaky":
            counts[x["id"]] = counts.get(x["id"], 0) + 1
    for x in _reruns(runs, prev):
        if x["result"] == "flaky":
            before[x["id"]] = before.get(x["id"], 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP]
    top = [{"id": k, "flaky": n, "previous": before.get(k, 0), "issue": _issue_of(k, issues)} for k, n in ranked]
    return {"weeks": weeks, "top": top, "unavailable": None}


def unavailable(reason: str) -> dict:
    return {"weeks": [], "top": [], "unavailable": reason}


def _pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.1f} %"


def render(sec: dict) -> str:
    out = ["## Flaky tests"]
    if sec.get("unavailable"):
        out.append(f"not available: {sec['unavailable']}")
        return "\n".join(out) + "\n"
    cur, prev = (sec["weeks"] + [{}, {}])[:2]
    if not cur.get("ci_runs"):
        out.append(f"{cur.get('week', '')}: no data for this week")
        return "\n".join(out) + "\n"

    def both(key: str, fmt=str) -> tuple[str, str]:
        return fmt(cur[key]), (fmt(prev[key]) if prev.get("ci_runs") else "no data for this week")

    a, b = both("rerun")
    out.append(f"rerun tests: {a} (previous {b})")
    for label, key, fmt in (("flaky", "flaky", str), ("failed", "failed", str), ("flaky share", "flaky_share", _pct),
                            ("quarantined at week end", "quarantined_end", str)):
        a, b = both(key, fmt)
        out.append(f"{label}: {a} ({b})")
    if sec["top"]:
        out.append("Most often flaky:")
        for i, t in enumerate(sec["top"], 1):
            issue = f", #{t['issue']}" if t.get("issue") else ""
            out.append(f"  {i}. {t['id']}: {t['flaky']} (previous {t['previous']}){issue}")
    return "\n".join(out) + "\n"
