# Update posts

## Publishing an Early Access beta or release candidate

To request a beta or RC, include a new version heading and reviewed notes in `docs/BETA.md` in the PR. Use one merge commit or squash commit per request. Ordinary merges leave this file alone. The first line is the tag prefixed by a Markdown heading marker, for example `# v0.2.0-beta.4` or `# v0.5.0-rc.1`. Never reuse an older version.

After main passes the container checks, approve the `release` environment in **Check container**. If dependencies changed, finish their protected publication first. The reusable publisher checks the current main revision, creates a prerelease after the scans, and publishes the version and `beta` in the same workflow. It checks anonymous access and updates the notes with the digest. A failed verification requires investigation even if the registry already changed. A newer main revision requires a fresh release request. Stable releases remain manual.

Every public post about a change starts with the same three-line header, so anyone can tell at a glance what changed and whether they need to act. Technical detail goes below it, for the people who want it.

This applies to: release notes, changelog version entries, pull request descriptions, and issue replies that announce a fix or give a status update.

```markdown
**In short:** <one plain sentence>
**Type:** <label(s)>
**Should you update?** <answer>

---

<technical details, as usual>
```

## In short

- One sentence, two at most. Plain words. Say what changes for the user, not how the code works.
- It doesn't have to be a true ELI5. "Fixed a memory leak so it uses less memory over time." is right. Explaining what caused the leak is not; that goes below the line.
- Big or deep changes still get one sentence. The size of the change doesn't change the size of the summary.
- Several changes in one post: name the most important one, then "plus smaller fixes".

## Type

| Label | Meaning |
| --- | --- |
| 🔒 Security | Fixes a security risk |
| ⚠️ Breaking | You must change something (a setting, mapping or config) when you update |
| 🐛 Bug fix | Something that was broken now works |
| ✨ Feature | Something new you can use |
| ⚡ Performance | Faster or lighter, same behavior |
| 🧹 Maintenance | Dependencies, docs, CI or cleanup; nothing you'll notice |

If several apply, list them all in the order of this table, e.g. `🔒 Security · 🐛 Bug fix`.

## Should you update?

Use one of these:

- **Yes, now.** Security fixes, and bugs that lose data or break the main feature.
- **Yes, when convenient.**
- **Only if …** e.g. "Only if you use the camera."
- **No need.** Maintenance only.

For a ⚠️ Breaking change, add what to do: "Yes, but read the upgrade steps below first."
For an issue status reply before a fix ships: "Not yet. The fix is coming in vX.Y.Z."

## Security posts

- Keep the summary generic: "Fixed a security risk. Please update." For several at once: "Fixed several security risks. Please update."
- Don't explain the vulnerability or how to exploit it in the header. In the technical section, link the advisory or CVE instead of describing the attack, at least until users have had time to update.
- Security fixes are always **Yes, now.**

## Examples

```markdown
**In short:** Fixed several security risks. Please update.
**Type:** 🔒 Security
**Should you update?** Yes, now.
```

```markdown
**In short:** Fixed a memory leak so it uses less memory over long runs, plus smaller fixes.
**Type:** 🐛 Bug fix · ⚡ Performance
**Should you update?** Yes, when convenient.
```

```markdown
**In short:** Renamed two settings; your old values carry over, but automations that use them need the new names.
**Type:** ⚠️ Breaking · ✨ Feature
**Should you update?** Yes, but read the upgrade steps below first.
```

```markdown
**In short:** Updated build dependencies. Nothing changes for you.
**Type:** 🧹 Maintenance
**Should you update?** No need.
```

## In this repository

Release notes start with the three-line update header. Follow it with **What's new**, **Upgrade notes**, **Known limitations**, and **Security**. In **Security**, link the release's `SECURITY-SUMMARY.md` and `image-scan.json` on one line. Mark those assets as pending until the publishing job attaches them.

Finish with a collapsed `<details>` block whose summary is **Technical details**. Put the image digest, source revision, dependency image and key, matching source release, and relevant workflow links there. Record the published digest after the workflow succeeds.
