# v0.5.0-rc.1

**In short:** Lighter startup, more resilient status checks and faster file selection.
**Type:** 🐛 Bug fix · ⚡ Performance · 🔧 Maintenance
**Should you update?** Only if you can test Early Access with backups. Wait for image publication to finish.

---

## What's new

The CUDA test waits for an idle desktop and runs with limited CPU threads. CPU and Vulkan modes skip the extra test process. Buzz initializes preferences in the desktop process instead of loading models in a separate helper. Temporary status write errors can recover. File requests have a socket inactivity timeout and individual selections update only the affected row.

## Upgrade notes

This release candidate uses the beta channel. Keep your previous image and matching appdata backup. Test in a disposable container first. Set BUZZ_CUDA_PROBE=off to skip the startup CUDA check without changing your inference settings. To isolate CPU behavior, use the CPU profile with BUZZ_FORCE_CPU=true and no GPU mapping.

## Known limitations

CPU smoke tests cover health after restart and persistence. They cannot establish hardware stability, GPU driver reliability or sustained inference performance. A yellow disabled check does not mean GPU acceleration is off. No change to microphone settings.
