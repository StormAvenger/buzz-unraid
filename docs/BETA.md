# v0.6.0-rc.1

**In short:** Test safer file transfers, recording recovery and optional Hermes access.
**Type:** 🔒 Security · 🐛 Bug fix · ✨ Feature
**Should you update?** Only for testing on a disposable instance. Leave production on stable.

---

## What's new

The updated base includes nginx 1.30.9. WebSocket upgrades require a matching browser host. The Rust file service replaces the legacy transfer endpoint and keeps folder listings available during downloads. Uploads preserve existing files. Files can recover Linux filenames that need renaming before ZIP export.

A recording model load failure now reports an error in the desktop. GPU status follows the same Force CPU rule as Buzz. CUDA 12.6 and PyTorch remain pinned.

Settings replaces Options and groups related controls. Settings → AI integrations adds an optional MCP endpoint with eight tools. Choose what the agent can access and copy the Hermes command. Rust validates requests, filters files and pages transcript reads. Jobs run through the existing Buzz queue.

## Upgrade notes

Keep separate test shares and back up appdata. Preserve Host and Origin at your proxy. Configure BUZZ_ALLOWED_HOSTS for additional DNS rebinding protection. The Early Access HTTPS port remains 8449. Check browser microphone permissions before recording.

MCP starts off. The advanced Unraid switch allows access to the setting by default. Set it to off to block MCP for everyone. No new port, volume or Hermes extension is required. Read [the setup guide](https://github.com/StormAvenger/buzz-unraid/blob/v0.6.0-rc.1/docs/MCP.md) before enabling access. Use a trusted network and dedicated test shares. Disable the integration before rolling back to the previous image.

## Known limitations

Only top-level files and selected installed local models are supported. An agent can submit one job when idle. The connected model provider may see transcript text. Confirm compatibility with your client, GPU and storage. CPU checks do not establish physical GPU support, memory usage or long-term stability.
