#!/bin/sh
# SPDX-License-Identifier: MIT
# Container command: apply BUZZ_MICROPHONE, then hand over to the GUI base's
# init. The base sets WEB_MICROPHONE=0 as an image default, which its init never
# overrides, so it is set here. The microphone is available by default; the
# browser only sends audio after the user clicks Microphone in the top bar.
set -eu
case "${BUZZ_MICROPHONE:-on}" in
    on|'')
        export WEB_MICROPHONE=1 BUZZ_MICROPHONE_MANAGED=1
        ;;
    proxy|https)
        # Values from v0.1.5-rc.1. Plain HTTP stays on the web port and HTTPS is
        # always offered on the secure web port, so both now mean "on".
        export WEB_MICROPHONE=1 BUZZ_MICROPHONE_MANAGED=1
        ;;
    off)
        ;;
    *)
        echo "[buzz] Unknown BUZZ_MICROPHONE value '${BUZZ_MICROPHONE}'; use on or off. Microphone stays off." >&2
        ;;
esac
exec /init "$@"
