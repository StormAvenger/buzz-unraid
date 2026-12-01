# Release tool pins

The December tool refresh uses actions/checkout v7.0.1, actions/upload-artifact v7.0.2 and docker/login-action v4.8.0, pinned to their official release-tag commit SHAs. Each exact action.yml declares Node 24. Checkout's newer fork protection is retained; these workflows use pull_request, push, workflow_dispatch and release, not privileged fork-code triggers. persist-credentials remains false. Artifact uploads keep the default archived mode, preserving multi-file uploads. Login still uses the existing temporary GHCR token; no permissions or environment approval settings are changed.

Trivy 0.77.0's multi-platform index digest was verified against the anonymous GHCR registry manifest and SHA-256 computed over its returned bytes. The HIGH/CRITICAL gate is unchanged. SECURITY-SUMMARY.md is generated from the actual scan before gate evaluation, retained with CI evidence, attached to releases and covered by regenerated SHA256SUMS. No image findings are checked into the repository.

Release notes begin with the short update header, followed by What's new, Upgrade notes, Known limitations and Security. Security contains links to that release's SECURITY-SUMMARY.md and image-scan.json. Put image digest, source revision, dependency image/key/source release and workflow links in a collapsed HTML details block titled Technical details. Use generic security wording in the short header and link technical reports rather than describing exploitation there.

Official references: [checkout release](https://github.com/actions/checkout/releases/tag/v7.0.1), [artifact release](https://github.com/actions/upload-artifact/releases/tag/v7.0.2), [login release](https://github.com/docker/login-action/releases/tag/v4.8.0), [Trivy release](https://github.com/aquasecurity/trivy/releases/tag/v0.77.0).

Private vulnerability reporting was confirmed enabled in the repository security settings. The manual image workflow requires entering the intended version instead of preselecting a stale release. For hardware and upload/download verification, use the [separate EA container procedure](EA-TESTING.md).
