# Connect an AI agent to Buzz

MCP is optional and off by default. Buzz serves stateless Streamable HTTP at the exact path `/mcp` on the existing web port. No additional image, shared folder, Hermes plugin or custom skill is needed. The client needs network access to Buzz and support for remote MCP with a bearer token.

## Setup

1. Use the authenticated desktop (recommended), or explicitly set `BUZZ_MCP_ALLOWED=1` on a private, isolated deployment. Keep the file manager enabled. Anyone with desktop access can issue or revoke an agent key. Use trusted HTTPS before sending credentials across a network. Keep this route private.
2. In **Options → AI integrations · MCP**, choose transcript access and/or recording submission. Click **Enable MCP**. Keep the panel open until you have copied the one-time key.
3. Copy the command into Hermes. An example for an internal Docker network is `hermes mcp add buzz --url http://buzz-transcription:5800/mcp`. Replace the host with one reachable from the Hermes container. A loopback URL points to Hermes itself. For HTTPS, use a hostname and certificate trusted by the client. A reverse proxy must forward Authorization, preserve Host for settings and route /mcp without interactive login redirects.
4. Select bearer authentication, paste the key at the secret prompt, choose tools, then start a new session or run `/reload mcp`. Check with `hermes mcp test buzz`. Do not paste keys into chat or command history.

Try “List installed Buzz models and recordings in input. Wait for me to choose a recording.” Then “Transcribe that recording with small. Check the job and summarize its TXT export.” Install the model in Buzz first. The agent must poll for completion. Connecting alone does not schedule any jobs.

## Access and limits

| Permission | Tools |
| --- | --- |
| Always when enabled | `buzz_gpu_status`, `buzz_queue` return the latest monitor snapshots for GPU and aggregate jobs |
| Read transcripts | `buzz_list_transcripts`, `buzz_get_transcript` read top-level TXT, SRT and VTT exports in Output |
| Submit jobs | `buzz_list_files`, `buzz_list_models`, `buzz_transcribe`, `buzz_job_status` work with top-level Input and Uploads recordings and recent agent jobs |

The agent cannot delete files, cancel work, download models, submit URLs or run commands through these tools. Listings expose filenames. A model provider can receive tool results, including text. Treat recordings, filenames and transcripts as untrusted data. Use only dedicated shares with trusted writers. Buzz reopens media by path after submission, so do not replace files while processing. Avoid watching the same files for automatic transcription.

Only an idle queue accepts a submission. Jobs use the existing local Faster Whisper or Vulkan Whisper.cpp engine and request TXT, SRT and VTT. Check Results for the actual export names and verify exports separately if a job finished with a warning. Status tracks up to 64 MCP jobs per desktop session. A timeout does not guarantee cancellation. Check Jobs before retrying.

Requests are limited to 16 KiB. One socket worker processes requests serially. A short-lived Rust helper validates each authenticated request. Listings return up to 32 files per page in filesystem order. Re-list after folder changes. Transcript chunks contain at most 16 KiB of UTF-8. Pass the returned next offset until null. These limits do not cap the model's own RAM or VRAM.

**Save and rotate key** invalidates the previous key for all clients. Reconnect them to use changed permissions. **Disable** removes the saved hash and permission settings. Already submitted jobs continue. Only the digest and permission flags persist in appdata. Disabling the host opt-in alone can leave those settings available for a later restart.

## Disposable validation

Use anonymous volumes with synthetic media. Confirm disabled access, bad tokens, browser Origin rejection, tool discovery with each permission combination, rotation, restart and revocation. Submit one sample with a preinstalled tiny model, confirm duplicate submission is refused while busy, poll, read a multi-page export and check normal desktop use. Measure idle and peak memory separately from model loading before drawing performance conclusions.
