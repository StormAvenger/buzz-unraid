# v0.5.0-rc.3

**In short:** Files streams downloads without creating temporary copies, and the standard web health check starts a smaller native helper.
**Type:** ⚡ Performance · 🔧 Maintenance
**Should you update?** Test on a disposable instance with backups after the image is published.

---

## What's new

- Stream previews and single downloads from checked file descriptors. ZIP exports use a one-shot Rust worker, with a bounded buffer and no second pass over the media.
- Check the default HTTP desktop through Rust using the Qt heartbeat and its process ID. Custom listener and secure modes retain the Python checker.
- Includes the compact toolbar and optional privacy-filtered diagnostic history.

## Upgrade notes

Keep existing mounts and configuration. No Rust toolchain is needed on the host. Use a test volume and compare extracted files before switching. Roll back using the previous image and matching appdata backup.

## Known limitations

The browser still buffers the downloaded blob. Existing file and batch limits apply. Avoid editing files during transfers. No transcription engine or GPU driver changes. No claim of improved inference speed or a fix for host resets.
