# Buzz Transcription for Unraid

**Early Access target v0.6.0-rc.1.** [Connect Hermes or another MCP client](docs/MCP.md) · [Files and batch transcription](docs/FILES.md). Check Releases for availability before testing. The public template still installs stable.

Run the [Buzz](https://github.com/chidiwilliams/buzz) desktop in a browser. Transcribe recordings on your Unraid server, then download text or timed subtitles. StormAvenger maintains this unofficial container.

[![Latest release](https://img.shields.io/github/v/release/StormAvenger/buzz-unraid)](https://github.com/StormAvenger/buzz-unraid/releases/latest)
[![License](https://img.shields.io/github/license/StormAvenger/buzz-unraid)](LICENSE)

## Features

- Real Buzz desktop, accessible in a browser.
- NVIDIA GPU acceleration for transcription.
- Upload files, download transcripts and manage files (folders, rename, delete) from the toolbar.
- Persistent settings, models, and history.
- Startup and GPU status with private diagnostics.
- Browser microphone for live recording, with an on/off button in the top bar.

## Requirements & supported hardware

Use an **amd64 Unraid server**. The default NVIDIA setup requires the **NVIDIA Driver plugin**.

- **Tested:** GTX 1080 (Pascal).
- **Expected to work, untested:** other NVIDIA GTX 10 through RTX 40 cards.
- **Experimental:** [Intel Arc and AMD Radeon setup](docs/VULKAN.md) for Whisper.cpp file transcription. Hardware testing pending.
- **Not supported yet:** RTX 50 (Blackwell) or Apple Silicon.
- The public template defaults to NVIDIA. CPU-only installations can omit the NVIDIA runtime.

Uses a CUDA 12.6 PyTorch build, the last line that supports Pascal GPUs.

## Install

For stable, open **Apps → search Buzz-Transcription → Install**. Choose your **Input folder** and **Output folder**, click **Apply**, then choose **WebUI** from the container’s icon menu.

Under **Show more settings**, verify folder permissions and choose your hardware. The default WebUI uses host port 8088. Early Access uses 8089 and separate data folders. Existing installations retain their saved settings.

| Hardware | Configuration |
|---|---|
| NVIDIA | Keep the NVIDIA runtime and leave Force CPU set to false. |
| CPU | Remove `--runtime=nvidia` from Extra Parameters and set Force CPU to true. |
| Intel or AMD | Remove `--runtime=nvidia`, leave Force CPU set to false, select the Vulkan vendor, map one render device and set its numeric group. Follow the [Vulkan guide](docs/VULKAN.md) for Whisper.cpp. |

Use lowercase `false` to permit GPU use. Buzz treats other strings, including `0`, as CPU mode. To cap system RAM, add a Docker limit such as `--memory=12g` in Extra Parameters. This optional example leaves GPU memory unchanged. A low limit can terminate the app during model loading. Test your largest job before relying on it.

## Using Buzz

1. Click **Upload** or drop audio or video onto the desktop page.
2. After the upload finishes, select recordings in **Files → Uploads** and choose **Transcribe**. Review the engine and output settings in Buzz. Skip this step if folder watch already imported them.
3. Open **Jobs** for this session's counts and reported progress. The timer shows elapsed work. If an automatic export fails, check the Jobs warning and save again from history. Automatic files with duplicate names get a numbered suffix. Optional background tab notifications contain no filenames.
4. Open **Files → Results** and filter by name or format to download a TXT, SRT or VTT file. Output is also available on the mapped share.
5. **Settings → AI integrations** lets you enable MCP without editing Docker. The advanced Unraid switch can block it completely. **Settings** also offers storage checks, fullscreen, file management, help and a preview of the local diagnostic report. Move to Trash is recoverable. Delete forever is permanent. The input mount stays read-only.
6. Choose **Settings / Transcription & display / Return to main page** to close a live window after confirming. File jobs keep running.

See [installation profiles, listener modes and testing](docs/WORKSPACE.md) for this release candidate.

## Folders

| Container folder | Default Unraid folder | Access | Purpose |
|---|---|---|---|
| `/config` | `/mnt/user/appdata/buzz-transcription` | Read/write | Settings, history, models and caches |
| `/input` | `/mnt/user/transcription-input` | Read-only | Existing recordings |
| `/uploads` | `/mnt/user/transcription-uploads` | Read/write | Browser uploads |
| `/output` | `/mnt/user/transcriptions` | Read/write | Transcripts and subtitles |

Writable folders must allow Unraid’s default user/group **99:100** (`nobody:users`) to write.

## Browser microphone

Buzz's live recording can use the microphone of the device you're browsing from. It is available by default; nothing is recorded until you turn it on.

1. Open Buzz at an `https://` address. Browsers only allow microphones on secure pages:
   - **Through an HTTPS proxy**, such as Tailscale Serve or a reverse proxy pointed at the normal web port.
   - **On your network:** the **Secure web port**, `https://SERVER-IP:8448` with the updated stable template or port `8449` with Early Access. Verify the server before accepting its self-signed certificate.
2. Click **Mic off** in the top bar and allow access. Click it again to turn it off.
3. In Buzz's live recording, keep **pulse** (or **default**) as the microphone and press **Record**.

On a plain `http://` address the microphone icon opens a panel that reads **Mic needs HTTPS**. Set **Browser microphone** to `off` to disable forwarding. Choose dual mode to retain the second HTTPS port. Existing installations with an explicit off setting must enable it. To use the Secure web port, add a Port mapping for container port `5801`.

## Updates & backups

`:beta` receives early-access builds and may be less tested on hardware.

Use `ghcr.io/stormavenger/buzz-unraid:latest` for stable updates, or a version tag from the [Releases page](https://github.com/StormAvenger/buzz-unraid/releases) to stay on a particular release. Check for updates on Unraid’s Docker page; for automatic installation, select Buzz in the **Auto Update Applications** plugin and choose a schedule.

Back up appdata before upgrading. Keep the previous image tag and its matching backup for rollback. Dependency updates are larger downloads than app-only updates, which reuse the dependency layers.

## Troubleshooting

- **GPU unavailable:** check the NVIDIA Driver plugin and GPU selection under **Show more settings**. In the container’s Console, run:

  ```sh
  python /opt/buzz/gpu-check.py
  python /opt/buzz/gpu-check.py --transcribe /input/sample.wav
  ```

  Replace `sample.wav` with a spoken recording in your Input folder; the second check downloads Tiny if needed.
- **Desktop looks small:** browser sidebar → **Settings → Scaling Mode → Remote Resizing**.
- **Permission errors:** check writable-folder ownership and permissions for **99:100**.
- **EA port 8089 in use:** change **Web port** under **Show more settings**.
- **Manual template fallback:** run in Unraid’s Terminal, then use **Docker → Add Container → Buzz-Transcription**:

  ```sh
  mkdir -p /boot/config/plugins/dockerMan/templates-user
  curl --fail --location -o /boot/config/plugins/dockerMan/templates-user/my-Buzz-Transcription.xml \
    https://raw.githubusercontent.com/StormAvenger/buzz-unraid/main/templates/buzz.xml
  ```

For more information about a problem, open **Settings → Diagnostics** and review before saving.

## Security & privacy

Keep the desktop private. Anyone with access can see recordings, manage writable files and issue an MCP key when integrations are available. Use a trusted HTTPS endpoint. Preserve the browser Host including port and Origin headers in a reverse proxy.

For protection against DNS rebinding, set `BUZZ_ALLOWED_HOSTS` to an exact comma-separated list of the DNS names or IPv4 addresses you use, without ports or spaces. Include the proxy hostname. Empty disables this extra check. Loopback stays available for health checks. If the desktop returns 403, review the list and proxy headers.

MCP starts disabled. To block activation, set `BUZZ_MCP_ALLOWED=off`. See [MCP permissions and revocation](docs/MCP.md).

This is a single-user session: browser connections share the desktop and history. Use a trusted LAN or VPN; login is disabled by default. Review the secure profile before enabling the desktop base's authentication. Telemetry is disabled, and diagnostics stay local until you choose to share them. The first model download comes from Hugging Face; later local transcription can run offline. URL imports and optional API features need their respective services.

## Limitations

Microphone support is enabled by default and requires user activation. CI includes a test tone; real browsers and microphones vary. Browser audio playback is unverified. Buzz plugins needing extra Python packages are unsupported. Faster Whisper is the tested backend.

## Support

Report problems through [GitHub Issues](https://github.com/StormAvenger/buzz-unraid/issues) and attach the **Diagnostics JSON**.

Building from source: [development guide](docs/DEVELOPMENT.md).

## License

Container-specific code and original assets are licensed under the [MIT License](LICENSE).

Buzz is also MIT licensed. Bundled third-party software retains its respective licenses; see [third-party notices](THIRD_PARTY_NOTICES.md).

## Local diagnostics and issue reports

Map /config to a persistent, writable Docker volume or an actual disk-backed appdata
directory. Verify the host path is mounted, especially on Unraid. A tmpfs or an
unmapped container directory cannot protect history across recreation.

Set BUZZ_HISTORY to normal (default), errors (startup and fault states), or off
(no history reads or writes). Restart after changing it. The monitor keeps the
latest 96 changes in /config/buzz-history.json with Unix UTC seconds. It samples
desktop, queue, storage warning and accelerator status. Backend indicates probe
configuration, not proof a job used a GPU. No extra GPU polling or idle disk
writes for history. Ordinary changes batch for up to a minute. Startup saves
immediately, with an early checkpoint for the first probe or urgent transition.
Subsequent urgent saves are limited to one per ten seconds. A sudden crash may
lose pending events or short jobs between samples. Check the Support status
for write failures. To erase retained history, stop Buzz and remove only that file.

In Settings → Diagnostics, Download status saves a filtered snapshot immediately.
Download with history includes recent events. Expand Preview filtered reports to inspect either format.
Attach it manually to an issue if comfortable. No automatic uploads. Anyone with
desktop access can see recent filtered activity, including relative timing.
Absolute dates, file paths, recordings, transcripts, task counts, device IDs and
raw errors are excluded. Never attach raw container logs without checking them.
