# Experimental Intel Arc and AMD Radeon file transcription

Requires an amd64 build with the updated dependency image. The published NVIDIA image may lack the drivers. Rebuild the dependencies and application per DEPENDENCIES.md. Hardware inference is unverified.

1. On Unraid, confirm the host driver exposes the intended GPU under /dev/dri/by-path. Resolve the render link with readlink -f and obtain its numeric group with `stat -c %g /dev/dri/renderD128`. Substitute your actual render node throughout.
2. In a disposable copy of the template with separate storage and ports, enable Advanced View. Remove `--runtime=nvidia`, retain `--shm-size=1g`, and add `--device=/dev/dri/renderD128:/dev/dri/renderD128`. Do not enable privileged mode.
3. Add variables `SUP_GROUP_IDS` with the numeric render group (append to existing groups separated by commas) and `BUZZ_VULKAN` with `intel` for Arc or `amd` for Radeon. Leave Force CPU disabled. For Compose layer compose.vulkan.yaml on compose.yaml, using RENDER_NODE, RENDER_GID and BUZZ_VULKAN. Leave out the NVIDIA overlay.
4. Start Buzz and look for the Vulkan device message in container logs. Choose **Whisper.cpp → Small** for a public audio file. Faster Whisper still uses CUDA for acceleration. The toolbar reports Vulkan detection separately. Live recording and speaker separation are outside this experiment.

## Verification

Run the bundled check as the desktop user with its supplementary render group. Supply a local Whisper.cpp GGML model and a short public 16 kHz mono speech WAV. For example, from the Unraid host adapt the container name and paths below. The default root console does not reproduce desktop permissions.

```sh
docker exec Buzz-Transcription-EA sh -c 'exec setpriv --reuid="$USER_ID" --regid="$GROUP_ID" --groups="$SUP_GROUP_IDS" /opt/venv/bin/python /opt/buzz/vulkan-check.py /input/ggml-small.bin /input/sample.wav'
```

This example requires setpriv and a nonempty numeric group list. The test checks for a Vulkan backend selection message, successful exit and nonempty output. Changes to upstream log wording can cause a false negative. No model is downloaded and no transcript or raw log is printed.

Repeat on both vendors. Compare a known speech sample against Force CPU with the same model. Verify correct text, exported timestamps and sustained compute activity on the selected GPU during inference using host GPU monitoring. A detected adapter or a successful transcript alone does not prove offload. Check the bundled whisper-cli build for Vulkan support if compute stays idle. Repeat without the device to check CPU fallback. Run the existing NVIDIA smoke test separately.

The default setting is off. Remove the custom variables and device mapping to undo the override. Restore the NVIDIA runtime only on NVIDIA hosts. Mesa and vulkan-tools require the normal dependency inventory, matching sources and scan before release.
