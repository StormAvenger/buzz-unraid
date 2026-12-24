#!/bin/sh
# SPDX-License-Identifier: MIT
set -eu
exec /usr/bin/python3 -I -S /opt/buzz/web_settings.py "$@"
