# v0.5.5-rc.1

**In short:** Buzz now uses Rust to start the desktop, monitor its health, manage files and protect transcript exports.
**Type:** ⚡ Performance · 🔧 Maintenance
**Should you update?** Try this candidate on a disposable instance with copies of your files. Keep production servers on v0.5.0 until you have tested your setup.

---

## What's new

- A Rust monitor checks desktop readiness, storage and GPU status. It keeps a bounded diagnostic history and defers the optional CUDA check until the desktop is idle.
- Files validates selections in Rust and passes open files directly to the download handler. Folder listings reach the browser without a second JSON conversion.
- Batch operations check for active jobs between changes. Trash and restore retain the hard-link fallback for compatible shares.
- Automatic transcription exports choose an unused name when a result already exists, including when two jobs finish together.

## Upgrade notes

After publication, use the existing beta channel or pin ghcr.io/stormavenger/buzz-unraid:0.5.5-rc.1. Keep your existing ports, mounts and settings. You do not need a Rust installation on Unraid.

Back up appdata first. Test a restart, a batch trash and restore, ZIP extraction, and two exports with the same name. To roll back, pin ghcr.io/stormavenger/buzz-unraid:0.5.0 and restore the matching appdata backup if needed.

## Known limitations

Linux CPU and browser checks do not establish physical GPU compatibility or long-term host stability. Test the intended storage driver and GPU separately. Intel and AMD Vulkan support remains experimental. The transcription engines are unchanged. The browser still buffers downloads, and existing batch and file size limits apply.
