# Verify the Early Access candidate in isolation

The target version is 0.2.0-beta.2. Confirm publication and image digest before pulling it. A source archive alone does not install a Docker image. Use a Linux amd64 test system with Git, Python 3.12, Node 24, Docker Compose and Chrome.

## Build locally

Use a clean Git checkout. Run `python3 scripts/ea-check.py --source-only` first. Running `python3 scripts/ea-check.py` also validates Compose, exercises the browser fixture, builds a local image and runs disposable checks and scans. It requires network access and a Docker daemon. It does not push. Use a dedicated host with sufficient storage and no conflicting test image tags. Do not run CI cleanup commands against a shared Docker builder.

## Install a separate Unraid profile

The default EA name is Buzz-Transcription-EA. Reserve ports 8089 and 8449. The test workspace uses /mnt/user/appdata/buzz-transcription-ea for settings and /mnt/user/buzz-ea for input, uploads and output. Create these as dedicated test directories with appropriate permissions for the app user. Do not reuse production appdata or expose this single-user desktop publicly. The public Community Apps template stays unchanged.

In the profiles ZIP the regular CPU and NVIDIA templates serve HTTP on 8089 and microphone HTTPS on 8449. The -https variants use HTTPS on 8089 with no second listener. Each XML points at the immutable tag recorded in IMAGE.txt. For Intel or AMD, run the bundled scripts/local-template.py with --image set to that reference. Use the generated templates or [build a local profile](WORKSPACE.md). All profiles share one EA name and test workspace, so test one at a time. Confirm the selected GPU and render group. The CPU and NVIDIA profiles require no render node. For Intel or AMD, generate the file on a development machine with the exact node and group from the Unraid host. Do not guess the group. Verify that your selected image tag actually exists before installing.

## Files and batch review

Test the [file workspace](FILES.md) in the disposable instance before relying on any bulk operation. Check the same-origin route through your actual proxy. Verify both HTTPS and the standard listener.

## Acceptance checklist

1. Open the secure EA listener and upload a public speech clip. Confirm Review uploads opens the native picker. Run two same-name transcriptions and check that prior files survive.
2. Check TXT, SRT and VTT exports, format filters and the elapsed time display. Test a read-only output or low-space condition in a disposable setup and verify the warning and history. Numbering applies to automatic exports only. On storage without hard links a new file may briefly appear while copying.
3. Test the GPU profile with [the hardware checks](VULKAN.md) or gpu-check.py for NVIDIA. Make sure a GPU performs actual inference. Compare with CPU on the same model and fixture.
4. Check mic start, permission refusal, disconnect and device loss. Verify auth, proxy routes and TLS settings using the [listener matrix](WORKSPACE.md).
5. Test clean restart, upgrade on a backup copy, recovery after interruption and rollback. Keep stable storage and releases untouched. Do not use private recordings or publish raw logs.
