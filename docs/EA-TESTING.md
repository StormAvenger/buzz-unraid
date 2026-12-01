# Test an Early Access image on Unraid

Use a separate disposable container and test folders. Keep the installed stable Buzz container and its appdata unchanged. These commands are for Unraid's terminal; they do not require host Python. Run them only after the referenced RC image has finished publishing.

## Create the test workspace

```sh
mkdir -p /mnt/user/appdata/buzz-transcription-ea /mnt/user/buzz-ea/input /mnt/user/buzz-ea/uploads /mnt/user/buzz-ea/output
curl -fL https://raw.githubusercontent.com/openai/whisper/main/tests/jfk.flac -o /mnt/user/buzz-ea/input/jfk.flac
chown -R 99:100 /mnt/user/appdata/buzz-transcription-ea /mnt/user/buzz-ea
```

The recording is a public sample from OpenAI Whisper's test suite. First transcription downloads the tiny model from Hugging Face into this test appdata folder.

## Start or update only the EA container

Use the immutable version tag for a reproducible test. Change the tag below to the RC being tested if a later candidate is published. Port 8089 must be free.

```sh
docker pull ghcr.io/stormavenger/buzz-unraid:0.1.4-rc.1
```

If the disposable `Buzz-Transcription-EA` container already exists, stop/remove only that named container before recreating it. Its test folders persist:

```sh
docker rm -f Buzz-Transcription-EA
```

For a first installation, skip the removal command. Create the EA container:

```sh
docker run -d --name Buzz-Transcription-EA \
  --runtime=nvidia --shm-size=1g \
  -p 8089:5800 \
  -e NVIDIA_VISIBLE_DEVICES=all \
  -e NVIDIA_DRIVER_CAPABILITIES=compute,utility \
  -e USER_ID=99 -e GROUP_ID=100 \
  -v /mnt/user/appdata/buzz-transcription-ea:/config \
  -v /mnt/user/buzz-ea/input:/input:ro \
  -v /mnt/user/buzz-ea/uploads:/uploads \
  -v /mnt/user/buzz-ea/output:/output \
  ghcr.io/stormavenger/buzz-unraid:0.1.4-rc.1
```

The moving `:beta` tag is available for following future early-access updates. Stable releases also advance beta; it is never intentionally held behind stable.

## Verify the GTX 1080

```sh
docker exec --user 99:100 Buzz-Transcription-EA python /opt/buzz/gpu-check.py
docker exec --user 99:100 Buzz-Transcription-EA python /opt/buzz/gpu-check.py --transcribe /input/jfk.flac
```

Both commands must report PASS. The second must return actual speech segments, not just a CUDA availability result. Record the GPU model/driver, image tag and result. Do not post raw logs containing private information.

## Verify browser transfers

1. Open the server's WebUI on port 8089 and wait for the desktop.
2. Use Upload files to upload a copy of the public sample from your computer.
3. In Buzz, click +. The picker should open `/uploads` and show the uploaded sample.
4. Transcribe using Faster Whisper and a small model. Confirm the job completes and its exports appear.
5. Use Download transcripts and open the resulting TXT/SRT/VTT file on your computer.
6. Check the icon, toolbar layout, Back to main page and Diagnostics download. Repeat at a narrow browser width.

Stable promotion requires the owner's confirmation that the GTX 1080 test and transfer check passed. CPU CI cannot provide that hardware confirmation. No microphone support or other backends are claimed by this procedure.
