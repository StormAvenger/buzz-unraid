# SPDX-License-Identifier: MIT
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('security_summary', Path(__file__).resolve().parents[1] / 'scripts/security-summary.py')
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)


class SecuritySummaryTests(unittest.TestCase):
    def report(self, findings):
        return {'SchemaVersion': 2, 'Results': [{'Vulnerabilities': findings}], 'Metadata': {'private': 'DO_NOT_COPY_METADATA'}}

    def test_counts_fixed_and_unfixed_findings_without_raw_metadata(self):
        report = self.report([
            {'Severity': 'HIGH', 'PkgName': 'alpha', 'VulnerabilityID': 'CVE-example', 'InstalledVersion': '1', 'FixedVersion': '2'},
            {'Severity': 'LOW', 'PkgName': 'alpha', 'VulnerabilityID': 'unfixed'},
            {'Severity': 'unexpected', 'PkgName': 'beta'},
        ])
        text = summary.summarize(report)
        for expected in ['| HIGH | 1 |', '| LOW | 1 |', '| UNKNOWN | 1 |', '| alpha | 2 |', '| HIGH | alpha | CVE-example | 1 | 2 |']:
            self.assertIn(expected, text)
        self.assertNotIn('DO_NOT_COPY_METADATA', text)
        self.assertNotIn('unfixed', text)

    def test_package_text_cannot_inject_html_or_table_rows(self):
        text = summary.summarize(self.report([{'PkgName': '<script>|\ninjected', 'Severity': 'LOW', 'FixedVersion': 'x'}]))
        self.assertNotIn('<script>', text)
        self.assertIn('&lt;script&gt;&#124; injected', text)

    def test_empty_and_malformed_reports(self):
        self.assertIn('No fixes are listed', summary.summarize(self.report([])))
        for report in [{}, {'SchemaVersion': 2, 'Results': []}, {'SchemaVersion': 2, 'Results': [None]}, self.report('bad'), self.report([None])]:
            with self.subTest(report=report), self.assertRaises(ValueError):
                summary.summarize(report)
