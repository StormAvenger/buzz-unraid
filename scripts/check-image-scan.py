#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stop publication on high/critical image findings or an invalid scan report."""
import argparse
from collections import Counter
import json
from pathlib import Path


def check_report(report, *, image=False):
    if not isinstance(report, dict):
        raise ValueError("Missing image report")
    coverage = set()
    results = report.get("Results")
    if report.get("SchemaVersion") != 2 or not isinstance(results, list) or not results:
        raise ValueError("Missing or unsupported Trivy image report")
    counts = Counter()
    blocked = []
    for result in results:
        if not isinstance(result, dict) or not result:
            raise ValueError("Invalid scan result")
        if result.get("Class") == "os-pkgs" and result.get("Type") == "ubuntu":
            coverage.add("ubuntu")
        if result.get("Class") == "lang-pkgs" and result.get("Type") == "python-pkg":
            coverage.add("python")
        findings = result.get("Vulnerabilities", [])
        if not isinstance(findings, list):
            raise ValueError("Invalid vulnerability list")
        for finding in findings:
            severity = finding.get("Severity") if isinstance(finding, dict) else None
            if severity not in ("UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"):
                raise ValueError("Invalid or missing vulnerability severity")
            counts[severity] += 1
            if severity in ("HIGH", "CRITICAL"):
                blocked.append(f"{finding.get('VulnerabilityID')}: {finding.get('PkgName')} "
                               f"{finding.get('InstalledVersion')} ({severity})")
    if blocked:
        raise ValueError("Image publication blocked by scan findings:\n" + "\n".join(blocked))
    if image and coverage != {"ubuntu", "python"}:
        raise ValueError("Missing Ubuntu or Python package coverage in image scan")
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print("Image scan severity counts:", check_report(json.loads(args.report.read_text()), image=True))
