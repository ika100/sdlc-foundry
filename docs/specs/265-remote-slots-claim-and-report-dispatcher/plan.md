---
spec_id: 265-remote-slots-claim-and-report-dispatcher
shape: platform
spec_hash: a6b3410d4ea5
summary: The build command on a remote slot also accepts a gh login in the folder GH_CONFIG_DIR names, read again at every git and gh call so the caller can renew it during the build; a GitHub variable still wins with one note line; the default gh folder and stored Claude logins never count
tasks:
  - id: t1
    title: The slot's GitHub login in GH_CONFIG_DIR (check, note line, absolute folder)
    files: [scripts/cplat/unattended.py, scripts/cplat/dispatch_build_claim.py, tests/cplat/test_unattended_env.py, tests/cplat/test_dispatch_build_claim.py]
    covers: [AC-265.14, AC-265.15, AC-265.16, AC-265.1, AC-265.2, AC-265.3, AC-265.4, AC-265.5, AC-265.6, AC-265.7, AC-265.8, AC-265.9, AC-265.10, AC-265.11, AC-265.12, AC-265.13]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The remote slot guide names the GitHub login, changelog fragment
    files: [docs/dispatch-remote.md, docs/changelog.d/1777-remote-slot-gh-login.added.md]
    covers: [AC-265.14, AC-265.15, AC-265.16]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 265 Remote slots claim and report dispatcher units (amendment: a renewable GitHub login, #1777)

This plan covers the amendment of 2026-12-28: AC-265.14 to AC-265.16 and A26 to A29. AC-265.1 to AC-265.13 are already built
and merged ([plan.v1.md](plan.v1.md), all tasks done). `cplat spec check` needs every active criterion in a task of this plan, so
t1 lists them as well. t1 changes the credential gate that every remote unit passes on its way into the build command, so the
round trip of AC-265.10 and every flow of AC-265.1 to AC-265.13 runs through the changed code. Their own code does not change.
t1's "Done when" re-runs their acceptance tests, and they must stay green.

The contract is in [design.md](design.md): the decision "Credentials on the slot", build-claim step 1, step 4 and step 7, and
"The slot's GitHub login". The testers write the acceptance tests of AC-265.14 to AC-265.16. These tests are in no task. The
existing `tests/cplat/test_265_build.py` keeps passing unchanged, because the conftest's `GH_CONFIG_DIR` is an empty folder, which
holds no login. No plugin, prompt or template changes, so no plugin version bump is needed. Nothing changes on the dispatcher's
machine (`start_missing`, `stored_gh_login`).

## t1 — The slot's GitHub login in GH_CONFIG_DIR (check, note line, absolute folder)

**Files:** scripts/cplat/unattended.py, scripts/cplat/dispatch_build_claim.py, tests/cplat/test_unattended_env.py, tests/cplat/test_dispatch_build_claim.py
**Covers:** AC-265.14, AC-265.15, AC-265.16 (new); AC-265.1 to AC-265.13 (built in plan.v1.md, kept green through the changed gate)
**Goal:** `cplat dispatch build-claim` accepts a `gh` login whose token is in the folder `GH_CONFIG_DIR` names, when neither
`GH_TOKEN` nor `GITHUB_TOKEN` is set. Every `git` and `gh` call of the build and of its sessions then reads that folder at the
moment of the call. With a variable set as well, the variable is used and one `note:` line says so. With neither, the build is
refused with a reason that names both ways to give a credential. A login in the default folder never counts.

**Implementation notes:**
- `unattended.py`: add `gh_config_login(host)`, `github_variable()` and `github_notice(host)`, exactly as design.md "The slot's
  GitHub login" defines them. Read `hosts.yml` with `yaml.safe_load`. Accept the host-level `oauth_token`, else
  `users[<host's user>].oauth_token`. Any `OSError`, `yaml.YAMLError`, `UnicodeDecodeError` or wrong type means False. Never read
  `XDG_CONFIG_HOME` or `~/.config/gh` here.
- `env_missing(host="github.com")`: the Claude tuple stays word for word. The GitHub tuple is only added when `github_variable()`
  is None and `gh_config_login(host)` is False. Its `why` is one of the two texts of design.md step 1, chosen by whether
  `GH_CONFIG_DIR` is set (non-empty). The path in that text is the value as given.
- Leave `start_missing`, `stored_gh_login` and `stored_claude_login` unchanged (they serve `cplat dispatch start` and `claim`).
- `dispatch_build_claim._load`: compute `host = os.environ.get("GH_HOST") or "github.com"`, as `clone_url` does, and call
  `env_missing(host)`. When nothing is missing:
  - print `note: <github_notice(host)>` on stderr when it is not None, before the claim file is read;
  - when `GH_CONFIG_DIR` is set, replace it in `os.environ` with `str(Path(v).expanduser().resolve())`.
- Change nothing in `_clone`, `_Pusher` or `_env`. The helper `!gh auth git-credential` and the inherited environment already
  read the folder at every call. Confirm that `_env` passes `GH_CONFIG_DIR`, `GH_TOKEN` and `GITHUB_TOKEN` through unchanged and
  adds no GitHub variable. Never print a token, and never print the contents of `hosts.yml`.
- Module docstrings: `unattended.py` gets one line for the slot login (#1777). `dispatch_build_claim.py`: "Credentials are only
  read from the environment" becomes "Credentials come from the environment, and for GitHub also from a gh login in the folder
  `GH_CONFIG_DIR` names (read again at every call)".
- `test_unattended_env.py`: keep the existing cases. In `test_stored_logins_do_not_count`, also unset `GH_CONFIG_DIR` or point it
  at an empty folder. Add these cases:
  - a token at host level counts, and a token under `users` counts;
  - a missing file, broken YAML, another host only, an empty token, or a `user` without a token does not count;
  - a default-folder `hosts.yml` (under `XDG_CONFIG_HOME`) with `GH_CONFIG_DIR` unset gives the `GH_TOKEN` tuple;
  - the two `why` texts;
  - `github_variable` gives `GH_TOKEN` before `GITHUB_TOKEN`, and an empty value counts as unset;
  - `github_notice` gives a line only with a variable and a counting login.
- `test_dispatch_build_claim.py`: add these cases:
  - the note line appears once with `GH_TOKEN` and a folder login;
  - there is no note line with an empty folder;
  - a relative `GH_CONFIG_DIR` reaches the headless env as an absolute path;
  - a folder login without either variable gets past step 1.

**Done when:**
- the acceptance tests of AC-265.14, AC-265.15 and AC-265.16 pass;
- the unit tests of both test files pass;
- every `tests/cplat/test_265_*.py` test passes, and so do `test_262_start.py`, `test_unattended.py` and `test_dispatch_cli_remote.py`.

## t2 — The remote slot guide names the GitHub login, changelog fragment

**Files:** docs/dispatch-remote.md, docs/changelog.d/1777-remote-slot-gh-login.added.md
**Covers:** AC-265.14, AC-265.15, AC-265.16
**Goal:** an owner who runs slots reads which credentials `build-claim` takes, and how to give it a GitHub login that can be
renewed during a long build.

**Implementation notes:**
- In the verb table, the `build-claim` row's "Where it runs" becomes: any machine with `CLAUDE_CODE_OAUTH_TOKEN` (or
  `ANTHROPIC_API_KEY`) and either `GH_TOKEN` (or `GITHUB_TOKEN`) or a `gh` login in the folder `GH_CONFIG_DIR` names.
- Add a paragraph **GitHub login.** after "Slots and leases" that says:
  - a token in a variable cannot change during a build;
  - for builds longer than the token lives, point `GH_CONFIG_DIR` at a folder of your own whose `hosts.yml` holds the token
    (`gh auth login --insecure-storage`, or write the file), and replace the token there whenever you like: the next push and the
    next `gh` call use it;
  - a login in your own default `gh` folder never counts;
  - with both given, the variable wins, and the build prints a `note:` line;
  - the Claude credential stays a variable.

  Include one short `hosts.yml` sample (`github.com:`, `user:`, `oauth_token: <token>`), marked
  `<!-- sample: manual: ... -->` like the loop sample.
- Do not put spec numbers in the guide outside a `## Background` section (`scripts/check-docs.py`).
- Fragment: one `added` paragraph in the format of `docs/changelog.d/README.md`, saying that a remote slot can renew its GitHub
  login during a build through `GH_CONFIG_DIR` (#1777), with a link to the spec.

**Done when:** `scripts/check-docs.py` passes and `cplat platform pr-check` finds the fragment.
