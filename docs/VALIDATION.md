# Validation

This page describes the current checks and their limits. Release-specific commits, digests, scan counts, source records and hardware results belong in the [GitHub release notes](https://github.com/StormAvenger/buzz-unraid/releases).

## Required automated checks

Use Linux amd64 with Cargo, rustc (1.75 or newer), Python 3.12 and Node.
Run `cargo test --locked --manifest-path scripts/runtime/Cargo.toml` for the native
runtime. The Python integration suite builds the worker in a temporary directory
and exercises real Linux file descriptors. A non-Linux run skips those tests.
The Docker build also tests the standalone ZIP encoder. Use anonymous volumes
for export collision tests and check the reported monitor RSS separately from
whole-container usage. The Rust toolchain stays in the build stage.

Run `python3 scripts/check-public-files.py`, `python3 -m unittest discover -s tests -v`, and `node --test tests/test_status.mjs`. Validate Compose, the Docker build context, and guarded patches before building the Linux amd64 image. The image build runs `check-install.py` against the actual runtime: decoder imports/resampling, main window, Qt heartbeat, live-window return, preferences and export routing.

Run `sh scripts/smoke-test.sh IMAGE` with disposable anonymous data. It verifies HTTP readiness, shared-memory status files, user writes and restart persistence. Publication also requires a clean-image inventory/notices, a valid scan with no HIGH or CRITICAL findings, complete matching sources, and checksums. Retain lower-severity findings in the report.

## Hardware and browser verification

### Stability isolation

Only test on a host that is stable without Buzz. Investigate host machine checks or unexpected resets before load tests. A passing container health check cannot rule out a host fault.

1. Use a disposable CPU profile with separate mounts, no GPU devices and `BUZZ_FORCE_CPU=true`. Check that the desktop becomes healthy after a cold start and repeated restarts. Observe memory, CPU and process counts with `docker stats`. Check the container restart count, OOM status and the host log.
2. Repeat with the intended GPU mapping and Force CPU off. On NVIDIA, set `BUZZ_CUDA_PROBE=off` to isolate the optional compute test. This setting does not disable GPU use in Buzz. Compare with the default probe enabled. It starts once after four idle seconds and uses single-threaded CPU math settings in its own process.
3. Use one public audio fixture and the same model for repeated jobs. Check output, queue behavior and memory after each batch. Stop on host errors, driver resets, increasing resource use without a plateau or repeated restarts. Verify a sustained idle period and a representative workload before promoting a candidate.

The disposable smoke test logs container memory and task counts, waits for a healthy desktop and checks the status endpoint again after restart. These are point-in-time observations, not peak usage.

Use disposable containers and public fixtures. On supported NVIDIA hardware run `gpu-check.py`, including an offline transcription using an existing model and a public speech sample. Detection alone is insufficient: actual CUDA computation and inference must work. Test startup/reconnection guidance, GPU availability, transfers, the main-page return and the locally downloaded diagnostic schema. Verify file permissions, read-only inputs, export destinations and recreation with the same test mappings when applicable.

For a published image, verify anonymous access, version/revision labels, versioned/stable digests, source availability and record checksums. Delete only the test containers and their disposable volumes. Never use production appdata for inventories or publish raw test logs containing user data.

## Current compatibility and limits

The validated baseline is Buzz 1.4.5, Python 3.12, PyTorch 2.8.0+cu126, Faster Whisper 1.2.1 and CTranslate2 4.6.2 on Unraid with a GTX 1080. This is one tested configuration, not a claim for every GPU or Buzz backend.

The browser microphone (`BUZZ_MICROPHONE`, default `on`) is checked by `scripts/smoke-microphone.sh`: with the default, a 440 Hz tone written to the base's Remote Microphone pipe must reach PortAudio's default input, the app user must see that input, and the page must load over HTTP on 5800 and HTTPS on 5801. With `off`, the microphone service, ALSA routing and secure port must be absent. A real browser, permission prompt and live Buzz recording need a separate manual check. Browser audio playback, larger models/other GPU families, speaker identification, speech separation, watched folders, database-changing rollback and server reboot/autostart need separate verification. A GPU availability badge reports compatibility, not an individual job's backend. Health status does not itself restart an unhealthy container. Community Applications approval and catalog visibility are separate from image publication.
