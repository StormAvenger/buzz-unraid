# Planned improvements

## Available in v0.1.2: startup and troubleshooting

- A startup screen waits for the real Buzz window and the browser desktop connection. A delayed or disconnected desktop shows guidance and a connection retry button.
- A GPU availability indicator checks CUDA computation and Faster Whisper capabilities once per application start. It also distinguishes Buzz's Force CPU setting. This is not live per-job GPU usage tracking.
- A Diagnostics button downloads a local JSON report of version numbers, readiness, GPU check outcomes, and a bounded status-event history. Reports deliberately exclude raw logs, media, transcripts, credentials, environment dumps, hostnames, IP addresses, private paths, and GPU UUIDs/serials. Nothing is uploaded automatically.

## Candidate changes pending runtime verification

The browser offers an explicit review step after upload, reports native task progress and provides a results filter. See [workspace deployment and validation](WORKSPACE.md).

## Next steps

1. Import exact confirmed batches after deduplicating folder-watch events, cancellations and reconnects. Preserve Upload only.
2. Associate individual exports with their job and offer safe direct downloads. Keep paths out of diagnostics.
3. Qualify each GPU independently and distinguish measured execution from capability.
4. Verify real microphone capture, authenticated routes, rollbacks and mobile interaction before making support claims.
