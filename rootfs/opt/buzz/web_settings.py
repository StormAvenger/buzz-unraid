# SPDX-License-Identifier: MIT
"""Resolve listener policy before the desktop base reads its environment."""
import os
import sys


def settings(env):
    mic = env.get("BUZZ_MICROPHONE", "on")
    enabled = mic in ("on", "proxy", "https")
    mode = env.get("BUZZ_WEB_MODE", "auto")
    if mode not in ("auto", "dual", "proxy", "secure"):
        raise ValueError("BUZZ_WEB_MODE must be auto, dual, proxy or secure")
    auth = env.get("WEB_AUTHENTICATION", "0").lower()
    secure = env.get("SECURE_CONNECTION", "0").lower()
    truth = {"true", "1", "yes", "on"}
    for flag in (auth, secure):
        if flag not in truth | {"false", "0", "no", "off"}:
            raise ValueError("Invalid web authentication or secure connection flag")
    # Never turn an existing encrypted-only or authenticated listener into HTTP.
    tls = auth in truth or secure in truth or mode == "secure" or mic == "https"
    dual = not tls and (mode == "dual" or (mode == "auto" and enabled and mic != "proxy"))
    return {
        "WEB_MICROPHONE": str(int(enabled)),
        "BUZZ_MICROPHONE_MANAGED": str(int(enabled)),
        "BUZZ_DUAL_WEB": str(int(dual)),
        "SECURE_CONNECTION": str(int(tls)),
        "WEB_AUTHENTICATION": str(int(auth in truth)),
        "WEB_AUTHENTICATION_ALLOW_INSECURE": "0",
    }


if __name__ == "__main__":
    os.environ.update(settings(os.environ))
    os.execv("/init", ["/init", *sys.argv[1:]])
