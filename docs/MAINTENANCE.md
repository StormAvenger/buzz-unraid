# Maintenance decisions

## Keep the existing application

The browser runs a remote desktop for Buzz, using jlesage/baseimage-gui. We do not maintain a replacement frontend, API, or job database. The base supplies the window manager, web server, file manager, audio bridge, user switching, and startup supervision. The main application runs as USER_ID/GROUP_ID. The base's service supervisor initializes as root; this is not a fully rootless image.

The small Buzz browser toolbar reuses the base's existing file manager and WebSocket service. `scripts/patch-web-ui.py` adds the toolbar assets to the page and extends the pinned file-manager module with an initial folder, a directory-ready event, and a guarded upload method. It validates every patch anchor before writing, so base changes fail the image build instead of silently breaking transfers. Uploads wait for the server to confirm `/uploads`; downloads open `/output`. The existing backend still enforces allowed paths, file permissions, and duplicate-name protection. No additional listening port or file-transfer service is added.

The **More / Return to main page** button uses the active noVNC desktop connection to send Ctrl+Alt+Home. A container-specific application shortcut closes visible live-recording windows through Buzz's normal cleanup path, then raises the existing main window. It does not restart Buzz or change the file-transcription queue/database. The toolbar imports the same versioned UI module as index.html so it shares the active connection. The build exercises actual keyboard navigation out of a live window with no microphone, repeated use, and preservation of the main window/database objects. Browser microphone behavior is described below.

The container provides the virtual display in software. CUDA is used for inference and does not require passing through a physical display, an X socket, or a whole GPU to a VM. No privileged mode or Docker socket is required.

## Startup status and private diagnostics

v0.1.2 adds a read-only `/buzz-status.json` snapshot to the existing web server, inheriting the desktop's optional authentication. It opens no new listening port. The snapshot is generated from an allowlist, never from raw logs, environment variables, media, file history, or exception strings. The browser constructs the diagnostic download from a second explicit allowlist and does not upload it anywhere.

A retained Qt timer writes a heartbeat only after the actual main window becomes visible and the event loop runs. The status monitor follows that application's process, checks heartbeat freshness, and performs a bounded CUDA/compute-type probe in a separate subprocess once per start. The browser requires both fresh application readiness and its active desktop connection before dismissing the startup screen. A GPU availability result describes compatibility, not which backend an individual job uses. CPU preference changes are picked up from the Qt heartbeat. Reports keep at most 40 status transitions, with relative seconds rather than private application log content.

The heartbeat and public snapshot live under `/dev/shm/buzz-status`, on Docker's shared-memory tmpfs. Their frequent updates do not write to the container's writable disk layer. The status endpoint also skips access-log entries so browser polling does not produce repeated disk writes; other web access/error logging remains unchanged. Startup recreates the directory with the application user/group ownership; nothing here needs persistence. The smoke test checks that both files are on the `/dev/shm` tmpfs and that the existing status URL still serves the snapshot. The template's existing shared-memory setting is sufficient; no new mapping is required.

The Docker healthcheck also requires the real window heartbeat. Build checks exercise the Qt timer, and the disposable smoke test checks the live HTTP snapshot. Host privacy tests inject unexpected fields and raw output to verify they cannot enter the downloaded report. Planned work is tracked in [ROADMAP.md](ROADMAP.md).

## Version pins

- GUI base: `jlesage/baseimage-gui:ubuntu-24.04-v4.15.1`.
- Build tool: `ghcr.io/astral-sh/uv:0.13.12`.
- Buzz: published Linux wheel `1.4.5`, including bundled Whisper.cpp and Demucs code.
- Python: Ubuntu 24.04's Python 3.12, matching that Buzz wheel.
- PyTorch/torchaudio: `2.10.0+cu126` via explicit official wheel URLs.
- Faster Whisper: `1.2.1`; CTranslate2: `4.9.1`; NumPy: `1.26.4`.
- All Python runtime dependencies are version-and-hash locked for Linux x86_64/glibc 2.39. Build bootstrap dependencies are locked separately.

OS packages are refreshed in dependency builds using the pinned GUI base's `upg-pkg all` helper, which runs `apt-get upgrade` after preparing the base's log symlink and account files; bump the reviewed `requirements/cu126/os-refresh` date to invalidate the cached upgrade layer and dependency key. App-only builds reuse the approved dependency image. The GUI base and uv build-tool images are pinned to immutable registry digests. Ubuntu packages still depend on the repositories at build time; this project does not claim byte-identical image builds.

Regenerate locks with uv 0.13.12 and `sh scripts/lock-dependencies.sh`. Review the changes before rebuilding; no startup-time dependency installs are configured.

## Deliberate compatibility overrides

Transformers is pinned to 5.25.0 for [CVE-2026-145808](https://github.com/advisories/GHSA-p9cj-vqc4-6qf6). Its Linux dependency lock includes huggingface-hub 2.5.0 and kernels 0.19.3. The image build imports Transformers and checks its installed version.

Buzz 1.4.5's metadata pins torch/torchaudio 2.8.0. The security update overrides both with official 2.10.0+cu126 wheels and pairs them with TorchCodec 0.10.0, as specified in the [TorchCodec release notes](https://github.com/meta-pytorch/torchcodec/releases/tag/v0.10.0). `--no-deps` installs the complete resolved lock without re-resolving Buzz's older pins. Package metadata is retained, so generic `pip check`/`uv pip check` may report this known disagreement. Do not treat resolution alone as runtime proof: the build verifies exact versions, packaged CUDA, compiled Pascal architecture support, TorchCodec audio decoding, and the real Buzz window. GPU inference still needs separate hardware testing. Faster Whisper remains the validated backend; speaker identification and separation need their own checks.

NeMo 2.8.0rc2 also pins fsspec 2024.12.0, Hydra <=1.3.2, and Lightning <=2.4.0. The release overrides these to fsspec[http] 2026.6.0, Hydra 1.3.8, and Lightning 2.6.6 to address the image scan's high-severity findings. The HTTP extra is explicit because replacing a dependency with an override can otherwise remove its extras. Setuptools 81.0.0 retains pkg_resources compatibility while updating vulnerable vendored tools; the bootstrap wheel version is 0.46.3. Build checks import the updated modules and create the real Buzz window. Faster Whisper remains the validated backend; NeMo transcription is not a supported/tested release claim. Keep these exceptions documented when evaluating generic metadata checks or updating the lock.

The installed W&B Python package remains available to satisfy upstream imports, but experiment tracking is disabled and its bundled tracking executables are removed in the builder before the runtime COPY. They are unnecessary for transcription, and the latest upstream wheel still bundles a Go runtime with a high-severity certificate-validation finding. Build checks verify the executable is absent and a disabled tracking run requires no service. Re-enable this feature only through a reviewed image rebuild with a fixed service.

The release workflow pins actions by their official repository commit SHAs and Trivy by the verified registry index digest. Checkout does not persist credentials. The image scan report is preserved, and publication stops on any HIGH or CRITICAL finding or a missing/invalid report. Lower-severity findings remain in the report for review. A Docker-based build-context check verifies that nested private notes, environment files, and Python caches are excluded.

Sources:

- [Buzz 1.4.5 dependency metadata](https://github.com/chidiwilliams/buzz/blob/v1.4.5/pyproject.toml)
- [TorchCodec compatibility table](https://github.com/meta-pytorch/torchcodec/releases/tag/v0.10.0)
- [PyTorch Pascal support in CUDA 12.6 builds](https://dev-discuss.pytorch.org/t/cuda-toolkit-version-and-architecture-support-update-maxwell-and-pascal-architecture-support-removed-in-cuda-12-8-and-12-9-builds/3128)
- [CTranslate2 compute-type support](https://opennmt.net/CTranslate2/quantization.html)
- [cuDNN 9.10.2 support matrix](https://docs.nvidia.com/deeplearning/cudnn/backend/v9.10.2/reference/support-matrix.html)
- [GUI base documentation](https://github.com/jlesage/docker-baseimage-gui)

## Narrow source changes

`scripts/patch-buzz.py` edits the pinned Buzz and Faster Whisper installations at eight guarded anchors:

1. File Faster Whisper inference: choose supported INT8 precision rather than requesting unsupported FP16 on Pascal.
2. Recording Faster Whisper inference: same selection. Browser microphone behavior is described below.
3. Plugin discovery: disabled plugins do not trigger package installation.
4. Runtime package installation: plugin dependencies must be included in the image and rebuilt. The explicit `BUZZ_CONTAINER_ALLOW_PACKAGE_INSTALLS=true` override is unsupported for the standard deployment and forfeits the locked-dependency guarantee.
5. Default export routing: use BUZZ_OUTPUT_DIRECTORY if a task has no explicit output directory. Explicit task destinations retain precedence.
6. Faster Whisper audio decoding: remove the obsolete metadata_errors keyword that PyAV 19 no longer accepts. The build decodes mono/stereo WAV data and checks resampling, so decoder API changes are exercised without requiring a GPU.

7. Main-page navigation: install an application-wide Ctrl+Alt+Home shortcut and its return handler in Buzz's Application class (two anchors). Live recording uses its existing close/stop cleanup, while the main window and file jobs stay in place.

The patch checks that every target appears exactly once before writing anything. If upstream changes, the image build fails until reviewed. Host tests cover CPU/Pascal/modern-GPU compute selection, output precedence, blocked runtime package installation, direct-wheel lock hashes, and atomic failure on upstream drift. Full-window and preference tests run inside the image build. No other upstream application source is intentionally changed.

First-run seeding uses Buzz's QSettings API, its actual `file_transcriber` preference group, and its model dataclass. The import picker defaults to `/uploads`, matching the browser uploader. A one-time migration changes the old `/input` default (or an empty preference) to `/uploads`, preserves custom folders, and records completion so later choices including `/input` survive restarts. Other missing settings are filled individually. Automatic export formats default to TXT/SRT/VTT. Build checks exercise fresh settings, legacy settings, custom paths and subsequent folder choices with real QSettings.

## Release gates

1. Validate source and Compose configuration.
2. Build on Linux amd64; pass real-window/import/preference/export-routing checks.
3. Pass the disposable browser/startup/permissions/persistence smoke test.
4. On the actual Unraid server, run `gpu-check.py` with and without a spoken recording.
5. Through the browser UI, verify a read-only server file and an uploaded file transcribe, results download, media plays, and exports land in the mapped output share.
6. Replace/recreate the container with the same mappings and confirm settings/history/models/results remain usable. Restart-only testing is insufficient for this gate.
7. Check that the source files are unchanged, permission failures are understandable, closing the app restarts it, and an interrupted job does not silently appear complete.
8. Record image size, disk usage, VRAM, timing, hardware/driver details, and remaining limitations.
9. Verify bundled third-party licenses/source obligations and image scan results; pin base digests; publish a versioned image only after these gates pass.

The normal GitHub workflow builds and tests only. The dependency publisher runs for reviewed dependency inputs on main and requires release-environment approval; it scans both images and collects matching upstream sources once. Publish image runs on app releases, builds from the approved dependency digest, smoke-tests and scans the full app, attaches fresh app inventory/notices and exact dependency-source links, then pushes versioned app images using the temporary repository token. App-only commits do not publish dependency images. Manual dispatch defaults to preparation without publishing. See PUBLISHING.md before the first public image release.

## December base and inference refresh

The GUI base 4.15.1 adds upstream desktop fixes and inherits 4.15.0's audio/display changes. Browser microphone use remains unverified for this container; it is not a release claim. Guarded web patches were checked against the actual 4.15.1 source tree before CI.

CTranslate2 4.9.1's official Linux build recipe uses CUDA 12.8 but explicitly compiles `60-real` and `61-real`, retaining Pascal targets. Its runtime compatibility with this cu126 environment must pass the container checks and a separate GTX 1080 transcription test. The PyTorch/torchaudio pair remains 2.10.0+cu126 with matching TorchCodec 0.10.0; a newer version alone does not justify dropping Pascal compatibility.

The base and uv index digests were obtained from the public Docker Hub and GHCR registry manifests respectively, with SHA-256 computed over the returned index bytes. uv 0.13.12's local release archive was checked against its official SHA-256 asset before lock generation. The runtime lock changes only CTranslate2's version/hashes and its removed setuptools dependency comment; the bootstrap lock is unchanged. Updated base recipes and additional GTK3, H.264 and microphone library sources are included in the corresponding-source inputs.

The refresh is gated with Trivy 0.77.0, pinned to its anonymous GHCR index digest verified from the registry response bytes. This ensures the dependency PR itself uses the updated scanner before merge; the HIGH/CRITICAL policy is unchanged.

## Browser microphone audio path

Buzz records through `sounddevice`, which uses Ubuntu's `libportaudio2`. That PortAudio build (19.6) has no PulseAudio host API, while the GUI base delivers browser microphone audio as a PulseAudio source. Ubuntu's `libasound2-plugins` supplies the ALSA `pulse` plugin, so an ALSA `default` device can be routed to PulseAudio. Installing the package alone changes no routing: the image still has no ALSA default override, and Buzz behaves as before until the opt-in microphone setting writes one at startup. Its Ubuntu sources are collected through the normal exact-version source path.

The command runs the Rust listener policy in buzz-runtime before the base init. See [network modes](WORKSPACE.md). Startup and the health probe use the same policy. ALSA forwarding depends only on the microphone switch. A second HTTPS listener depends on BUZZ_DUAL_WEB. The internal Whisper.cpp recording server is bound to loopback.

The native window owns session counters in memory. The Qt heartbeat passes only the counters, phase and integer progress to the monitor. Filesystem access checks run on a background thread once per minute so unavailable mounts cannot block the monitor loop. Neither storage state nor task counts enter diagnostic downloads. A completed browser transfer offers the native Ctrl+Alt+U shortcut, with the user choosing files. No extra task database or write endpoint is involved.

## Native runtime

The Rust crate in scripts/runtime handles listener policy, process readiness,
Vulkan selection, the background monitor, history, workspace operations and
publication of staged exports. The ZIP encoder lives in scripts/native.rs.
Regenerate Cargo.lock only for reviewed crate changes. Build with the lockfile
and retain the crate notices in the final image.

The HTTP adapter checks origin, method and request size before starting a worker.
It supplies allowed mounts separately from browser input. Rust pins directories,
checks each selection and asks Qt about active jobs before each destructive
operation. Its private socket uses one-byte markers for busy queries, results,
serialized listings and descriptor transfers. A successful download returns
open descriptors via SCM_RIGHTS. No user-selected path is passed in argv.
The Qt thread checks media selection again before opening the review dialog.

The Python callbacks integrate with Buzz, Qt, PyTorch and CTranslate2. The TLS
adapter probes loopback only. Browser controls use noVNC's JavaScript and DOM
interfaces. Host build and release utilities remain independent of the runtime.
