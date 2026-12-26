# Desktop candidate testing

Use a disposable install on a trusted network. Keep the prior tag and a matching appdata backup. Do not point a test container at production folders or a live transcription queue. Use a separate container name, ports and empty writable mounts. No release or production image is supplied.

## GPU acceleration light

Open **GPU acceleration** in the toolbar to see the startup check, detected model when available, backend and compatible engine. CUDA also reports total device memory. Press Escape or click outside to close.

- Green means CUDA compute and Faster Whisper compatibility checks passed.
- Yellow means checking, CPU mode, stale status or a Vulkan device detected without verified transcription.
- Red means unavailable, failed, timed out or automatic CPU fallback. Open the dropdown for troubleshooting.

The check covers the configured backend at startup. It does not measure live GPU usage or list every card in the host. Downloaded diagnostics exclude the model and memory.

## Choose an install profile

The public template stays on stable. Local templates are generated separately from scripts/early-access.xml.in. The normal template preserves the NVIDIA runtime. For an independent local template run the matching command from a complete candidate checkout. Set --image to the exact locally built tag. The generator leaves the public template URL blank. Check name, paths, ports and image before applying.

```sh
python3 scripts/local-template.py --image buzz-unraid:0.2.0-beta.2 --hardware nvidia > nvidia.xml
python3 scripts/local-template.py --image buzz-unraid:0.2.0-beta.2 --hardware cpu > cpu.xml
node=/dev/dri/renderD128
group=$(stat -c %g "$node")
python3 scripts/local-template.py --image buzz-unraid:0.2.0-beta.2 --hardware intel --node "$node" --group "$group" > intel.xml
python3 scripts/local-template.py --image buzz-unraid:0.2.0-beta.2 --hardware amd --node "$node" --group "$group" > amd.xml
```

Choose the actual host render node first. Use only the matching template. Map a single node without privileged mode. Add --secure for HTTPS on the main port with an HTTPS WebUI link. The generator changes the runtime arguments before Docker starts. Switching an environment variable inside an existing container cannot remove an NVIDIA runtime requirement. Users of the normal template must remove --runtime=nvidia manually for CPU or Mesa.

For Compose, use compose.yaml alone with BUZZ_FORCE_CPU=true for CPU. Layer compose.nvidia.yaml only for NVIDIA. For Mesa set RENDER_NODE, RENDER_GID and BUZZ_VULKAN (intel or amd) and use compose.yaml with compose.vulkan.yaml. Limit BIND_ADDRESS to the intended interface. Review port mappings when changing modes. Do not combine GPU overlays.

First run seeds Whisper.cpp Small for Mesa, otherwise Faster Whisper Small. Existing user choices win. Check the selected engine manually after switching hardware. Vulkan detection does not establish GPU inference. Follow [VULKAN.md](VULKAN.md) on both vendors. File and live transcription are distinct tests.

## Listener matrix

| BUZZ_WEB_MODE | Main port 5800 | Secondary 5801 |
|---|---|---|
| auto | HTTP | HTTPS with default mic on, closed with mic off |
| dual | HTTP | HTTPS regardless of mic |
| proxy | HTTP for trusted reverse proxy | Closed |
| secure | HTTPS | Closed |

BUZZ_MICROPHONE=off disables forwarding in every mode. The legacy https setting preserves HTTPS on 5800 and legacy proxy in auto mode uses HTTP on 5800 only. SECURE_CONNECTION=1 or WEB_AUTHENTICATION=1 always selects HTTPS on the main port. Use https with the mapped main port in that case. The default Unraid HTTP WebUI link cannot detect manual changes. The default dual ports are 8089/8449 for the separate Unraid EA profile and 5800/5801 in Compose. Avoid exposing either listener to the internet. In proxy mode ensure direct HTTP access is restricted by the host.

The base's optional login shares one desktop. Provision the account file according to the [pinned base documentation](https://github.com/jlesage/docker-baseimage-gui/tree/v4.15.1#web-authentication) before enabling it. Do not place secrets in a public template. Confirm anonymous access is denied for desktop, file transfer, status, audio and microphone connections before relying on login. Test expiration, logout, health and reconnection. No separate user isolation is provided.

## Candidate checks

1. Run the existing Linux container workflow on a reviewed branch. Require real Trivy Ubuntu and Python package results for both images. Preserve sources, notices, checksums, layer evidence and rollback instructions.
2. Try the synthetic browser fixture with python3 scripts/test-toolbar.py. Also use the real WebUI at phone, tablet and desktop widths. Check keyboard focus, resizing, fullscreen and the closed panel. The fixture uses fake transport.
3. Upload two public clips, cancel one more, repeat a name and reconnect. Verify Review uploads appears after transfer and opens the native picker. The user still selects the exact files. Never combine manual submission with folder watch for the same batch.
4. Compare Jobs with native events for success, skip, cancellation and failure. Counts reset when the Buzz process restarts. Confirm no filenames, media or raw logs in the status and downloaded report. Storage is sampled once a minute and flags writable mounts below one GiB.
5. Confirm HTTPS microphone permission denial, grant, device removal, real transcription, page close, disconnect and reconnect. Sending audio means forwarding to the desktop. Start recording separately in Buzz.
6. Verify CPU-only startup, Pascal CUDA regression, real GPU use on each advertised device, offline cached jobs, low free space, interruption, upgrades from the prior RC and rollback using matching backups. Record exact versions and test outcomes. Keep unproven hardware experimental.
