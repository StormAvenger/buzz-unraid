#!/bin/sh
# SPDX-License-Identifier: MIT
# Container command: apply the single BUZZ_MICROPHONE setting, then hand over to
# the GUI base's init. The base sets WEB_MICROPHONE=0 and SECURE_CONNECTION=0 as
# image defaults, which its init never overrides, so they are set here.
# BUZZ_MICROPHONE=off leaves both untouched, so direct base settings still work.
set -eu
case "${BUZZ_MICROPHONE:-off}" in
    proxy)
        export WEB_MICROPHONE=1
        ;;
    https)
        export WEB_MICROPHONE=1 SECURE_CONNECTION=1
        ;;
    off|'')
        ;;
    *)
        echo "[buzz] Unknown BUZZ_MICROPHONE value '${BUZZ_MICROPHONE}'; use off, proxy or https. Microphone stays off." >&2
        ;;
esac
exec /init "$@"
