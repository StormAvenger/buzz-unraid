# v0.2.0-beta.4

**In short:** Open the GPU acceleration light to see what Buzz detected.
**Type:** ✨ Feature
**Should you update?** Only if you use Early Access. Wait for image publication to finish.

---

## What's new

The toolbar shows a light and a text label. Open it for the detected model, backend, compatible engine, CUDA memory when available and troubleshooting guidance. Downloaded diagnostics omit the model and memory.

## Upgrade notes

Back up your settings and keep the existing beta tag, ports and mounts. No GPU configuration changes are required.

## Known limitations

The startup check covers the configured backend and one device. Green means CUDA compatibility checks passed. Yellow covers an unverified Vulkan device, CPU mode, checking or stale status. Red indicates failure or fallback. This is not a live utilization meter. Intel and AMD inference still needs hardware testing.
