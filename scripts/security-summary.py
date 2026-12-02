#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Summarize clean-image Trivy findings without copying raw report metadata."""
import argparse
from collections import Counter
import json
from pathlib import Path

SEVERITIES = ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'UNKNOWN')


def cell(value):
    return str(value or '—').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('|', '&#124;').replace('\r', ' ').replace('\n', ' ').replace('`', '&#96;')


def summarize(report):
    results = report.get('Results')
    if report.get('SchemaVersion') != 2 or not isinstance(results, list) or not results:
        raise ValueError('Missing or unsupported Trivy image report')
    findings = []
    for result in results:
        if not isinstance(result, dict):
            raise ValueError('Malformed scan result')
        vulnerabilities = result.get('Vulnerabilities') or []
        if not isinstance(vulnerabilities, list):
            raise ValueError('Malformed vulnerability list')
        for finding in vulnerabilities:
            if not isinstance(finding, dict):
                raise ValueError('Malformed vulnerability')
            findings.append(finding)
    severity = Counter(f.get('Severity') if f.get('Severity') in SEVERITIES else 'UNKNOWN' for f in findings)
    packages = Counter(str(f.get('PkgName', 'Unknown')) for f in findings)
    lines = ['# Image security summary', '',
             'Generated from this release’s image-scan.json. Counts describe scanner findings, not unique vulnerabilities. A scan is a snapshot and does not prove the absence of vulnerabilities.', '',
             '| Severity | Findings |', '| --- | ---: |']
    lines += [f'| {name} | {severity[name]} |' for name in SEVERITIES]
    lines += ['', '## Packages with the most findings', '', '| Package | Findings |', '| --- | ---: |']
    lines += [f'| {cell(name)} | {count} |' for name, count in sorted(packages.items(), key=lambda item: (-item[1], item[0]))[:10]]
    if not packages:
        lines.append('| None | 0 |')
    fixes = [f for f in findings if f.get('FixedVersion')]
    lines += ['', '## Findings with fixes available', '',
              'These are upstream scanner recommendations; compatibility and rebuild verification are still required.', '']
    if fixes:
        lines += ['| Severity | Package | Finding | Installed | Fixed |', '| --- | --- | --- | --- | --- |']
        for f in sorted(fixes, key=lambda f: (SEVERITIES.index(f.get('Severity')) if f.get('Severity') in SEVERITIES else 4, str(f.get('PkgName', '')), str(f.get('VulnerabilityID', '')))):
            lines.append('| ' + ' | '.join(cell(f.get(k)) for k in ('Severity', 'PkgName', 'VulnerabilityID', 'InstalledVersion', 'FixedVersion')) + ' |')
    else:
        lines.append('No fixes are listed in the scan report.')
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(summarize(json.loads(args.report.read_text())))
