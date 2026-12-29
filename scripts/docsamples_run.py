#!/usr/bin/env python3
"""Run the `fast` and `e2e` blocks of the reader pages (spec 225).

  docsamples_run.py --mode fast|e2e [--work DIR] [--system NAME] [--port P] [PAGE...]

Prints `==> doc block <rel>:<line>` before each block and `FAIL <rel>:<line>: <reason>` for a failure; the last line is
`doc blocks: <n> run, <f> failed`. Exit 1 when a block failed, or when an `e2e` run ran 0 blocks (it then prints
`doc samples: checked nothing: ...` before the count line, spec 289). No network access of its own: `fast` blocks run with a closed
proxy, `UV_OFFLINE=1` and a `gh` shim.
"""
import argparse
import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docsamples import SHELL_LANGS, YAML_LANGS, Block, blocks, check_manifest, reader_pages, sample_system  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = {"fast": 60, "e2e": 600}
CLOSED_PROXY = "http://127.0.0.1:9"
GH_MESSAGE = "gh: no network in a fast sample"


@dataclass
class Env:
    root: Path = ROOT
    work: Path | None = None
    system: str | None = None  # the e2e's system name
    port: str | None = None
    page_system: str | None = None  # the example system of the page (set per page)


@dataclass
class Result:
    block: Block
    ok: bool
    output: str
    reason: str | None = None


# ---------------- comparison ----------------

_PATTERNS = [
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?"), "<time>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<id>"),
    (re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?\b"), "<time>"),
    (re.compile(r"\b\d+(\.\d+)? ?(ms|s|min)\b"), "<duration>"),
    (re.compile(r"\b[0-9a-f]{7,64}\b"), "<hash>"),
]


def normalise(text: str, *, scratch: Path | None) -> str:
    if scratch is not None:
        for p in {str(scratch), str(scratch.resolve())}:
            text = text.replace(p, "<tmp>")
    home = os.environ.get("HOME")
    if home and len(home) > 1:
        text = text.replace(home, "~")
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    lines = [ln.rstrip() for ln in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _line_match(produced: list[str], expected: list[str]) -> bool:
    """Both lists match; an expected line `...` stands for zero or more produced lines."""
    memo: dict[tuple[int, int], bool] = {}

    def go(i: int, j: int) -> bool:
        if (i, j) in memo:
            return memo[(i, j)]
        if j == len(expected):
            res = i == len(produced)
        elif expected[j] == "...":
            res = any(go(k, j + 1) for k in range(i, len(produced) + 1))
        else:
            res = i < len(produced) and produced[i] == expected[j] and go(i + 1, j + 1)
        memo[(i, j)] = res
        return res

    return go(0, 0)


def matches(produced: str, expected: str) -> bool:
    return _line_match(normalise(produced, scratch=None).splitlines(), normalise(expected, scratch=None).splitlines())


def _first_difference(produced: str, expected: str) -> str:
    p, e = produced.splitlines(), expected.splitlines()
    for i in range(max(len(p), len(e))):
        a = e[i] if i < len(e) else "<end of output>"
        b = p[i] if i < len(p) else "<end of output>"
        if a == "...":
            break
        if a != b:
            return f"expected {a!r}, produced {b!r}"
    return f"expected {expected.splitlines()[:3]!r}, produced {p[:3]!r}"


# ---------------- generated repositories ----------------

_repo_cache: dict[str, Path] = {}
_cache_dir: list[Path] = []


def _git(args: list[str], cwd: Path) -> None:
    env = {**os.environ, **_git_identity()}
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


def _git_identity() -> dict[str, str]:
    return {"GIT_AUTHOR_NAME": "Doc Sample", "GIT_AUTHOR_EMAIL": "doc@example.invalid",
            "GIT_COMMITTER_NAME": "Doc Sample", "GIT_COMMITTER_EMAIL": "doc@example.invalid"}


def generated_repo(shape: str, root: Path) -> Path:
    """A repository generated once per process from templates/<shape>; raises ValueError with the failure reason."""
    if shape in _repo_cache:
        return _repo_cache[shape]
    template = root / "templates" / shape
    if not template.is_dir():
        raise ValueError(f"unknown shape {shape}")
    if not _cache_dir:
        d = Path(tempfile.mkdtemp(prefix="docsamples-repos-"))
        atexit.register(shutil.rmtree, d, True)
        _cache_dir.append(d)
    dest = _cache_dir[0] / shape
    cmd = ["uv", "tool", "run", "--from", "copier", "copier", "copy", str(template), str(dest), "--defaults", "--trust",
           "--skip-tasks", "--data", f"project_name=demo-{shape}"]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=300)
        _git(["init", "-q", "-b", "main"], dest)
        _git(["add", "-A"], dest)
        _git(["commit", "-q", "-m", "initial"], dest)
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as e:
        detail = (getattr(e, "stderr", "") or str(e)).strip().splitlines()[-3:]
        raise ValueError(f"cannot generate repository for shape {shape}: {' '.join(detail)}") from e
    _repo_cache[shape] = dest
    return dest


# ---------------- running ----------------

def _write_shims(bindir: Path, root: Path) -> None:
    bindir.mkdir(parents=True, exist_ok=True)
    shims = {
        "cplat": f'#!/bin/sh\nexec "{sys.executable}" "{root}/scripts/cplat/cplat.py" "$@"\n',
        "gh": f'#!/bin/sh\necho "{GH_MESSAGE}" >&2\nexit 1\n',
    }
    for name, body in shims.items():
        path = bindir / name
        path.write_text(body)
        path.chmod(0o755)


def _environment(env: Env, mode: str, tmp: Path, home: Path) -> dict[str, str]:
    bindir = tmp / "bin"
    _write_shims(bindir, env.root)
    out = {k: v for k, v in os.environ.items() if not k.startswith("CPLAT_") and k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    out.update(_git_identity())
    out["PATH"] = f"{bindir}{os.pathsep}{out.get('PATH', '')}"
    if mode == "fast":
        home.mkdir(parents=True, exist_ok=True)
        out.update(HOME=str(home), HTTP_PROXY=CLOSED_PROXY, HTTPS_PROXY=CLOSED_PROXY, ALL_PROXY=CLOSED_PROXY, UV_OFFLINE="1")
    else:
        out.setdefault("LOCAL_CLUSTER", "1")
        out.setdefault("WITH_ARGO", "0")
    return out


def _split_console(text: str) -> tuple[str, str]:
    """(commands, expected output) of a console block: `$ ` lines are commands, a trailing backslash joins the next line."""
    commands, expected, lines, i = [], [], text.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("$ "):
            cmd = line[2:]
            while cmd.endswith("\\") and i + 1 < len(lines):
                i += 1
                cmd += "\n" + lines[i]
            commands.append(cmd)
        else:
            expected.append(line)
        i += 1
    return "\n".join(commands), "\n".join(expected)


def _substitute(text: str, env: Env) -> str:
    if env.page_system and env.system:
        text = re.sub(rf"(?<![\w-]){re.escape(env.page_system)}(?!\w)", env.system, text)
    if env.port:
        text = text.replace("localhost:8088", f"localhost:{env.port}")
    return text


def _tail(output: str) -> str:
    return " | ".join(output.strip().splitlines()[-5:])


def run_block(block: Block, *, mode: Literal["fast", "e2e"], env: Env, files: dict[str, str],
              expected: str | None = None) -> Result:
    """Run one fast or e2e block; `expected` is the text of the `output` block that follows it."""
    with tempfile.TemporaryDirectory(prefix="docsample-") as t:
        tmp = Path(t)
        scratch = tmp / "scratch"
        text = block.text
        if mode == "e2e":
            text = _substitute(text, env)
            expected = _substitute(expected, env) if expected is not None else None
            where = block.attrs.get("cwd", "gitops")
            work = env.work or Path.cwd()
            scratch = work / f"{env.system}-gitops" if where == "gitops" else work / where
        elif (shape := block.attrs.get("repo")):
            try:
                shutil.copytree(generated_repo(shape, env.root), scratch, symlinks=True)
            except ValueError as e:
                return Result(block, False, "", str(e))
        else:
            scratch.mkdir()
        if mode == "fast":
            for name, content in files.items():
                (scratch / name).parent.mkdir(parents=True, exist_ok=True)
                (scratch / name).write_text(content)

        if block.lang in YAML_LANGS:
            return _run_yaml(block, scratch)

        if block.lang in ("console", "shell-session"):
            text, console_expected = _split_console(text)
            if console_expected:
                expected = console_expected
        script = tmp / "block.sh"
        script.write_text(text + "\n")
        limit = TIMEOUT[mode]
        try:
            p = subprocess.run(["bash", "-euo", "pipefail", str(script)], cwd=scratch, env=_environment(env, mode, tmp, tmp / "home"),
                               capture_output=True, text=True, timeout=limit, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return Result(block, False, "", f"timeout after {limit} s")
        output = p.stdout + p.stderr
        if p.returncode != 0:
            return Result(block, False, output, f"exit {p.returncode}: {_tail(output)}")
        if expected is not None:
            produced = normalise(output, scratch=scratch)
            if not matches(produced, expected):
                return Result(block, False, output, f"output differs: {_first_difference(produced, normalise(expected, scratch=None))}")
        return Result(block, True, output)


def _run_yaml(block: Block, scratch: Path) -> Result:
    try:
        data = yaml.safe_load(block.text)
    except yaml.YAMLError as e:
        return Result(block, False, "", f"invalid YAML: {' '.join(str(e).split())}")
    err = check_manifest(block.text) if isinstance(data, dict) else None
    if err:
        return Result(block, False, "", err)
    return Result(block, True, "")


def run_page(page: Path, *, mode: Literal["fast", "e2e"], env: Env, progress=None) -> list[Result]:
    """Run the page's blocks of the mode in page order; `file=` blocks feed the later fast blocks."""
    import dataclasses
    env = dataclasses.replace(env, page_system=sample_system(page))
    bs = blocks(page)
    files: dict[str, str] = {}
    results: list[Result] = []
    for i, b in enumerate(bs):
        if b.marker in ("fast", "illustration") and b.lang in YAML_LANGS and "file" in b.attrs and mode == "fast":
            files[b.attrs["file"]] = b.text
        if b.marker != mode or b.lang not in SHELL_LANGS | YAML_LANGS:
            continue
        if b.lang in YAML_LANGS and mode == "e2e":
            continue
        following = bs[i + 1] if i + 1 < len(bs) else None
        expected = following.text if following is not None and following.marker == "output" else None
        if progress:
            progress(b)
        r = run_block(b, mode=mode, env=env, files=dict(files), expected=expected)
        results.append(r)
        if progress:
            progress(b, r)
    return results


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="docsamples_run.py", description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=("fast", "e2e"), required=True)
    ap.add_argument("--work", type=Path)
    ap.add_argument("--system")
    ap.add_argument("--port")
    ap.add_argument("pages", nargs="*")
    args = ap.parse_args(argv)
    if args.mode == "e2e" and not (args.work and args.system):
        ap.error("--mode e2e needs --work and --system")
    env = Env(root=ROOT, work=args.work.resolve() if args.work else None, system=args.system, port=args.port)
    pages = [ROOT / p for p in args.pages] if args.pages else reader_pages()
    ran = failed = 0

    for page in pages:
        rel = page.resolve().relative_to(ROOT).as_posix()

        def progress(b: Block, r: Result | None = None, rel: str = rel) -> None:
            nonlocal ran, failed
            if r is None:
                print(f"==> doc block {rel}:{b.line}", flush=True)
                return
            ran += 1
            if not r.ok:
                failed += 1
                print(f"FAIL {rel}:{b.line}: {r.reason}", flush=True)

        run_page(page, mode=args.mode, env=env, progress=progress)
    empty = args.mode == "e2e" and ran == 0
    if empty:  # a gate that checked nothing fails (ADR-074)
        print("doc samples: checked nothing: no `e2e` sample ran - mark at least one shell or console block of a reader page e2e")
    print(f"doc blocks: {ran} run, {failed} failed")
    return 1 if failed or empty else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
