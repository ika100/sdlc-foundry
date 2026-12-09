"""Shared helpers of the image scan tests (#1177, spec 232, spec 236; not a test module, never collected).

The image scan verdict of `cplat component release wait` comes from Trivy's JSON report, which the templates upload as an
`image-scan-*` artifact (spec 236). `trivy_report` builds such a report from (package, id, severity) rows, every row a
fixed finding."""


def trivy_report(rows: list[tuple[str, str, str]]) -> dict:
    """A Trivy JSON report with one fixed vulnerability per (pkg, id, severity) row."""
    return {"SchemaVersion": 2, "Results": [{"Target": "ghcr.io/acme/web (debian 13.8)", "Vulnerabilities": [
        {"VulnerabilityID": cve, "PkgName": pkg, "InstalledVersion": "3.5.1-1", "FixedVersion": "3.5.1-2", "Severity": sev}
        for pkg, cve, sev in rows]}]}
