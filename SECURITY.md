# Security

The latest stable release is supported. Older images and early-access builds remain available, but fixes are delivered through a new release.

Clean dependency and application images are scanned with a pinned Trivy release. Publication stops on HIGH or CRITICAL vulnerability findings, invalid scan reports, missing corresponding sources, or failed runtime/browser checks. Approval does not bypass these gates. Scan results are a point-in-time assessment, not a guarantee that an image has no vulnerabilities.

New app releases built with this workflow include `image-scan.json`, `SECURITY-SUMMARY.md`, inventory, notices and `SHA256SUMS`. The summary lists severity counts, the packages with most findings, and findings with an upstream fix. The matching dependency release contains dependency sources and records. Reports are release assets; scan results are not committed to the source repository.

Report suspected vulnerabilities privately through [GitHub private vulnerability reporting](https://github.com/StormAvenger/buzz-unraid/security/advisories/new). Do not publish exploit details or private data in public issues. Include the image version and a minimal reproduction using synthetic or public input. Do not send recordings, transcripts, credentials, appdata or raw diagnostic logs.
