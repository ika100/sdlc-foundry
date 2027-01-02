"""The transport of the run store (spec 087, ADR-032): a private GitHub repo written through `gh api`.

One file per run, one commit per batch (Git Data API), a non-forced ref update that is retried when another machine
moved the branch. Every subprocess call goes through `gh()`, so tests can fake GitHub.

#1225: a store opened with a `cache_dir` keeps each day it read there, keyed by that day's git tree id. `read` first asks
the tree ids of all days in one small query and fetches the texts only of the days whose tree changed (today, mostly):
the whole store's records of a month took 6 to 12 s, the tree ids take well under one.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import core
from typing import Protocol

MAX_ATTEMPTS = 3
DAY_TIMEOUT = 30.0          # one busy day alone, after its multi-day query timed out (#1285)
DAYS_PER_QUERY = 3       # a query returns every record text of its days: keep it well inside one call's 10s
PARALLEL_QUERIES = 6      # day chunks asked at once: 30 days in about one call's time, not 11 calls in a row (J20-1)


class StoreError(Exception):
    """Any failure of the run store transport."""


class StoreMissing(StoreError):
    """404: no such repo, or no access."""


class StoreUnreachable(StoreError):
    """gh missing, not logged in, timeout, 5xx, rejected write."""


def monotonic() -> float:   # the one clock of the 20 s budget (runs reads it too; tests replace it)
    return time.monotonic()


def store_host() -> str:
    """The run store's GitHub host: CPLAT_RUNS_HOST, else the GH_HOST the user set, else github.com; never the GitHub
    Enterprise host of the repo `cplat next` reads (`core.origin_gh_host`), where the store does not live (#1361)."""
    return (os.environ.get("CPLAT_RUNS_HOST") or "").strip().lower() or core.user_gh_host() or core.GITHUB_HOST


def web_url(slug: str) -> str:
    """https://<store host>/<owner>/<name> of the run store."""
    return f"https://{store_host()}/{slug}"


def gh(args: list[str], *, input: str | None = None, timeout: float = 10.0) -> tuple[int, str, str]:
    """`gh <args>` on the store's host -> (exit code, stdout, stderr). Never raises: a timeout is (124, "", "timeout"), a
    missing gh 127."""
    import ghaccess
    try:
        proc = subprocess.run(["gh", *args], input=input, text=True, capture_output=True, timeout=max(timeout, 0.1),
                              env={**os.environ, "GH_HOST": store_host(), **ghaccess.full_login(f"use the run store {os.environ.get('CPLAT_RUNS_REPO', '').strip() or store_host()}")})
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except FileNotFoundError:
        return 127, "", "gh is not installed"
    except Exception as e:  # noqa: BLE001  (recording must never crash a run)
        return 127, "", f"{type(e).__name__}: {e}"
    return proc.returncode, proc.stdout, proc.stderr


class Store(Protocol):
    slug: str

    def visibility(self, deadline: float | None = None) -> str: ...
    def create_private(self) -> None: ...
    def put(self, files: dict[str, str], message: str, deadline: float | None = None) -> None: ...
    def read(self, days: list[datetime.date], deadline: float | None = None, prefix: str = "runs") -> list[tuple[str, str]]: ...
    def read_file(self, path: str, deadline: float | None = None) -> str | None: ...


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else "no output"


def record_path(record: dict) -> str:
    """runs/YYYY/MM/DD/<run_id>.json (day = ended_at), or the `.<followup>.<sha1(signature)[:12]>.json` form of a follow-up."""
    if record.get("followup"):
        day = str(record.get("run_ended_at") or record.get("at", ""))[:10]   # spec 287: a review sits next to its run
        name = f"{record['run_id']}.{record['followup']}.{hashlib.sha1(str(record['signature']).encode()).hexdigest()[:12]}.json"
    else:
        day = str(record.get("ended_at", ""))[:10]
        name = f"{record['run_id']}.json"
    y, m, d = day.split("-")
    return f"runs/{y}/{m}/{d}/{name}"


def audit_path(event: dict) -> str:
    """audit/YYYY/MM/DD/<event_id>.json (day = at)."""
    y, m, d = str(event.get("at", ""))[:10].split("-")
    return f"audit/{y}/{m}/{d}/{event['event_id']}.json"


class GitHubStore:
    def __init__(self, slug: str, cache_dir: Path | None = None):
        self.slug = slug
        self.branch: str | None = None
        self.cache_dir = cache_dir

    def _call(self, args: list[str], *, body: dict | None = None, deadline: float | None = None,
              timeout: float = 10.0) -> tuple[int, str, str]:
        if deadline is not None:
            timeout = min(timeout, deadline - monotonic())
            if timeout < 1.0:
                return 124, "", "timeout"
        if body is not None:
            return gh([*args, "--input", "-"], input=json.dumps(body), timeout=timeout)
        return gh(args, timeout=timeout)

    def _api(self, path: str, *, method: str = "GET", body: dict | None = None, deadline: float | None = None) -> dict:
        args = ["api", f"repos/{self.slug}/{path}".rstrip("/")]
        if method != "GET":
            args += ["-X", method]
        code, out, err = self._call(args, body=body, deadline=deadline)
        if code != 0:
            raise _ApiError(code, err or out)
        try:
            return json.loads(out) if out.strip() else {}
        except ValueError:
            return {}

    def visibility(self, deadline: float | None = None) -> str:
        code, out, err = self._call(["api", f"repos/{self.slug}"], deadline=deadline)
        if code != 0:
            if "404" in err or "Not Found" in err:
                raise StoreMissing(f"{self.slug} not found")
            raise StoreUnreachable(_last_line(err or out))
        try:
            data = json.loads(out)
        except ValueError:
            raise StoreUnreachable("unreadable answer from gh api") from None
        self.branch = data.get("default_branch") or self.branch or "main"
        vis = data.get("visibility")
        if not vis:
            vis = "private" if data.get("private") else "public"
        return str(vis)

    def create_private(self) -> None:
        code, out, err = gh(["repo", "create", self.slug, "--private", "--add-readme", "--description",
                             "sdlc-foundry run records (private)"], timeout=30.0)
        if code != 0:
            raise StoreUnreachable(_last_line(err or out))

    def _head(self, deadline: float | None) -> str:
        path = f"git/ref/heads/{self.branch}"
        try:
            return self._api(path, deadline=deadline)["object"]["sha"]
        except _ApiError as e:
            if not e.empty_repo:
                raise StoreUnreachable(e.reason) from None
        try:
            self._api("contents/README.md", method="PUT", deadline=deadline,
                      body={"message": "init", "content": "IyBSdW4gcmVjb3JkcwoK"})   # "# Run records\n\n"
        except _ApiError:
            pass   # someone else initialised it meanwhile; the next read tells
        try:
            return self._api(path, deadline=deadline)["object"]["sha"]
        except (_ApiError, KeyError) as e:
            raise StoreUnreachable(getattr(e, "reason", "no branch head")) from None

    def put(self, files: dict[str, str], message: str, deadline: float | None = None) -> None:
        if self.branch is None:
            self.visibility(deadline)
        tree_entries = [{"path": p, "mode": "100644", "type": "blob", "content": t} for p, t in files.items()]
        for _ in range(MAX_ATTEMPTS):
            try:
                head = self._head(deadline)
                base = self._api(f"git/commits/{head}", deadline=deadline)["tree"]["sha"]
                tree = self._api("git/trees", method="POST", body={"base_tree": base, "tree": tree_entries}, deadline=deadline)["sha"]
                commit = self._api("git/commits", method="POST", body={"message": message, "tree": tree, "parents": [head]},
                                   deadline=deadline)["sha"]
                self._api(f"git/refs/heads/{self.branch}", method="PATCH", body={"sha": commit, "force": False}, deadline=deadline)
                return
            except _ApiError as e:
                if e.race:
                    continue
                raise StoreUnreachable(e.reason) from None
            except KeyError:
                raise StoreUnreachable("unexpected answer from gh api") from None
        raise StoreUnreachable("concurrent writes")

    def read_file(self, path: str, deadline: float | None = None) -> str | None:
        """The text of one file of the default branch, or None when it does not exist."""
        code, out, err = self._call(["api", f"repos/{self.slug}/contents/{path}", "-H", "Accept: application/vnd.github.raw+json"],
                                    deadline=deadline)
        if code == 0:
            return out
        if "404" in err or "Not Found" in err:
            return None
        raise StoreUnreachable(_last_line(err or out))

    def read(self, days: list[datetime.date], deadline: float | None = None, prefix: str = "runs") -> list[tuple[str, str]]:
        """(path, text) of every file of `days`, in day order. With a `cache_dir` only the days whose tree id changed
        since the cached read are fetched (#1225); a failing tree id query falls back to fetching every day."""
        if self.cache_dir is None:
            fetched = self._fetch(days, deadline, prefix)
            return [f for d in days for f in fetched.get(d, (None, []))[1]]
        try:
            oids = self._tree_ids(days, deadline, prefix)
        except StoreUnreachable:
            oids = None
        found: dict[datetime.date, list[tuple[str, str]]] = {}
        missing = []
        for d in days:
            if oids is not None and oids.get(d) is None:
                found[d] = []                                   # no such day directory: nothing to fetch
                continue
            cached = self._cached(prefix, d)
            if oids is not None and cached is not None and cached[0] == oids[d]:
                found[d] = cached[1]
            else:
                missing.append(d)
        for d, (oid, files) in self._fetch(missing, deadline, prefix).items():
            found[d] = files
            if oid:
                self._keep(prefix, d, oid, files)
        return [f for d in days for f in found.get(d, [])]

    def _fetch(self, days: list[datetime.date], deadline: float | None,
               prefix: str) -> dict[datetime.date, tuple[str | None, list[tuple[str, str]]]]:
        chunks = [days[i:i + DAYS_PER_QUERY] for i in range(0, len(days), DAYS_PER_QUERY)]
        if len(chunks) <= 1:
            parts = [self._read_days(c, deadline, prefix) for c in chunks]
        else:
            with ThreadPoolExecutor(max_workers=min(PARALLEL_QUERIES, len(chunks))) as pool:
                parts = list(pool.map(lambda c: self._read_days(c, deadline, prefix), chunks))
        return {d: got for part in parts for d, got in part.items()}

    def _query(self, fields: str, deadline: float | None, *, timeout: float = 10.0, retry: bool = True) -> dict:
        owner, _, name = self.slug.partition("/")
        query = f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {fields} }} }}"
        args = ["api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"]
        code, text, err = self._call(args, deadline=deadline, timeout=timeout)
        if code == 124 and retry:                               # a slow answer is retried once, not the whole read
            code, text, err = self._call(args, deadline=deadline, timeout=timeout)
        if code != 0:
            raise StoreUnreachable(_last_line(err or text))
        try:
            return json.loads(text)["data"]["repository"] or {}
        except (ValueError, KeyError, TypeError):
            raise StoreUnreachable("unreadable answer from gh api graphql") from None

    def _tree_ids(self, days: list[datetime.date], deadline: float | None, prefix: str) -> dict[datetime.date, str | None]:
        """The git tree id of each day directory (None: no such directory), in one query."""
        if not days:
            return {}
        fields = " ".join(f'd{n}: object(expression: "HEAD:{prefix}/{d:%Y/%m/%d}") {{ ... on Tree {{ oid }} }}'
                          for n, d in enumerate(days))
        repo = self._query(fields, deadline)
        return {d: (repo.get(f"d{n}") or {}).get("oid") for n, d in enumerate(days)}

    def _read_days(self, chunk: list[datetime.date], deadline: float | None,
                   prefix: str) -> dict[datetime.date, tuple[str | None, list[tuple[str, str]]]]:
        """(tree id, files) of each day of `chunk`. A chunk of several busy days that times out is read one day per call
        with a longer timeout (#1285), so only a store that is really unreachable fails."""
        if len(chunk) > 1:
            try:
                return self._read_chunk(chunk, deadline, prefix, retry=False)
            except StoreUnreachable as e:
                if str(e) != "timeout":
                    raise
            out: dict[datetime.date, tuple[str | None, list[tuple[str, str]]]] = {}
            for d in chunk:
                out.update(self._read_chunk([d], deadline, prefix, timeout=DAY_TIMEOUT))
            return out
        return self._read_chunk(chunk, deadline, prefix)

    def _read_chunk(self, chunk: list[datetime.date], deadline: float | None, prefix: str, *, timeout: float = 10.0,
                    retry: bool = True) -> dict[datetime.date, tuple[str | None, list[tuple[str, str]]]]:
        dirs = {f"d{n}": (d, f"{prefix}/{d:%Y/%m/%d}") for n, d in enumerate(chunk)}
        fields = " ".join(
            f'{alias}: object(expression: "HEAD:{path}") {{ ... on Tree {{ oid entries {{ name object {{ ... on Blob {{ text }} }} }} }} }}'
            for alias, (_, path) in dirs.items())
        repo = self._query(fields, deadline, timeout=timeout, retry=retry)
        out: dict[datetime.date, tuple[str | None, list[tuple[str, str]]]] = {}
        for alias, (d, path) in dirs.items():
            tree = repo.get(alias) or {}
            files = []
            for entry in tree.get("entries") or []:
                blob = entry.get("object") or {}
                if blob.get("text") is not None:
                    files.append((f"{path}/{entry['name']}", blob["text"]))
            out[d] = (tree.get("oid"), files)
        return out

    def _cache_file(self, prefix: str, day: datetime.date) -> Path:
        assert self.cache_dir is not None
        return self.cache_dir / self.slug.replace("/", "__") / f"{prefix}-{day:%Y-%m-%d}.json"

    def _cached(self, prefix: str, day: datetime.date) -> tuple[str, list[tuple[str, str]]] | None:
        try:
            doc = json.loads(self._cache_file(prefix, day).read_text())
            return str(doc["oid"]), [(str(p), str(t)) for p, t in doc["files"]]
        except Exception:  # noqa: BLE001 - a missing or broken cache file is fetched again
            return None

    def _keep(self, prefix: str, day: datetime.date, oid: str, files: list[tuple[str, str]]) -> None:
        path = self._cache_file(prefix, day)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
            tmp.write_text(json.dumps({"oid": oid, "files": files}))
            os.replace(tmp, path)
        except OSError:
            pass   # the cache only saves time; a read never fails for it


class _ApiError(Exception):
    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code, self.reason = code, _last_line(text)
        low = text.lower()
        self.race = any(m in low for m in ("not a fast forward", "http 422", "http 409")) and "readme" not in low \
            and "workflow" not in low
        self.empty_repo = "404" in low or "409" in low or "empty" in low or "not found" in low
