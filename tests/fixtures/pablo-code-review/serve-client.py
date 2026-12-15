#!/usr/bin/env python3
"""HTTP client of the pablo-code-review serve tests: one request to the loopback port.

Usage: serve-client.py <port> <GET|POST> <target> [--header NAME=VALUE]... [--no-host] [--body FILE] [--out FILE]
Prints the status, then one `header <name>: <value>` line per hardening header; the answer body goes to --out.
A Host header is the port's own unless --header Host=... replaces it or --no-host drops it; a connection error prints
`error <class>` and exits 1.
"""

import http.client
import ipaddress
import socket
import sys

LOOPBACK = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))
HARDENING = ("Cache-Control", "Referrer-Policy", "X-Content-Type-Options", "X-Frame-Options", "Content-Security-Policy")


def main(argv: list[str]) -> int:
    port, method, target, *rest = argv
    headers: dict[str, str] = {}
    body = None
    out = None
    skip_host = False
    while rest:
        flag = rest.pop(0)
        if flag == "--header":
            name, _, value = rest.pop(0).partition("=")
            headers[name] = value
        elif flag == "--no-host":
            skip_host = True
        elif flag == "--body":
            body = open(rest.pop(0), "rb").read()
        elif flag == "--out":
            out = rest.pop(0)
    skip_host = skip_host or "Host" in headers
    connection = http.client.HTTPConnection(LOOPBACK, int(port), timeout=10)
    try:
        connection.putrequest(method, target, skip_host=skip_host, skip_accept_encoding=True)
        for name, value in headers.items():
            connection.putheader(name, value)
        if body is not None:
            connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body)
        answer = connection.getresponse()
        data = answer.read()
    except OSError as error:
        print(f"error {type(error).__name__}")
        return 1
    if out:
        with open(out, "wb") as stream:
            stream.write(data)
    print(answer.status)
    for name in HARDENING:
        print(f"header {name}: {answer.getheader(name)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
