# SPDX-License-Identifier: MIT
"""Probe only the base-generated loopback certificate, without redirects or proxies."""
import http.client
import ssl
import sys

context = ssl._create_unverified_context()
connection = http.client.HTTPSConnection("127.0.0.1", int(sys.argv[1]), timeout=4, context=context)
try:
    connection.request("GET", "/")
    if connection.getresponse().status != 200:
        raise SystemExit(1)
finally:
    connection.close()
