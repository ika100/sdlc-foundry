"""Shared helpers of the image scan tests (#1177, spec 232, #1242; not a test module, never collected).

`gh run view --job <id> --log` prints every line as `<job>\t<step>\t<timestamp> <text>`. The scan step is named "Scan the
image for fixable HIGH/CRITICAL vulnerabilities", prints the repo's .trivyignore.yaml, then Trivy's table. The two files in
fixtures/trivy/ are that step of real docker (amd64) jobs (journey 36), with the owner and repo names replaced:
`clean-scan-run-log.txt` (0 findings, the template's .trivyignore.yaml printed) and `findings-scan-run-log.txt` (two HIGH
libssl findings, the second one in a merged row with a blank severity cell)."""
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "trivy"
TS = "2026-12-04T14:30:00.0000000Z"
STEP = "Scan the image for fixable HIGH/CRITICAL vulnerabilities"
RULE = "─"


def real_log(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _row(cells: list[str], widths: list[int], edge: str = "│") -> str:
    return edge + edge.join(f" {c:<{w}} " for c, w in zip(cells, widths)) + edge


def trivy_log(job: str, rows: list[tuple[str, str, str]]) -> str:
    """A docker job's log whose scan printed Trivy's table with `rows` (pkg, id, severity), shaped like a real one: the
    printed .trivyignore.yaml example, the target line, `Total:`, the header row, one row per finding and a closing rule."""
    head = ["Library", "Vulnerability", "Severity", "Status", "Installed Version", "Fixed Version", "Title"]
    body = [[pkg, cve, sev, "fixed", "3.5.1-1", "3.5.1-2", "openssl: x"] for pkg, cve, sev in rows]
    widths = [max(len(r[i]) for r in [head, *body]) for i in range(len(head))]
    rule = lambda a, b, c: a + b.join(RULE * (w + 2) for w in widths) + c  # noqa: E731
    texts = ["#12 DONE 3.1s"]
    step = ["Using YAML ignorefile '.trivyignore.yaml':", "# vulnerabilities:", "#   - id: CVE-0000-00000",
            "vulnerabilities: []", "ghcr.io/acme/web@sha256:abc (debian 13.8)", "=" * 40,
            (f"Total: {len(rows)} (HIGH: {sum(s == 'HIGH' for *_, s in rows)}, "
             f"CRITICAL: {sum(s == 'CRITICAL' for *_, s in rows)})"), "",
            rule("┌", "┬", "┐"), _row(head, widths), rule("├", "┼", "┤"), *[_row(r, widths) for r in body],
            rule("└", "┴", "┘")]
    lines = [f"{job}\tBuild\t{TS} {t}" for t in texts] + [f"{job}\t{STEP}\t{TS} {t}" for t in step]
    return "\n".join(lines) + "\n"
