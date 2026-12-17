#!/usr/bin/env python3
"""HTTP client of the pablo-code-review serve tests: one request to the loopback port.

Usage: serve-client.py <port> <GET|POST> <target> [--header NAME=VALUE]... [--no-host] [--body FILE] [--out FILE]
                       [--reset-after FILE]
--reset-after FILE sends the request, waits until FILE is not empty (at most 5 seconds), then closes the connection with
SO_LINGER 0, so the peer's reply write meets a reset, and prints `reset`; it reads no answer.
Prints the status, then one `header <name>: <value>` line per hardening header; the answer body goes to --out.
A Host header is the port's own unless --header Host=... replaces it or --no-host drops it; a connection error prints
`error <class>` and exits 1.
"""

import http.client
import ipaddress
import socket
import struct
import sys
import time
from pathlib import Path

LOOPBACK = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))
HARDENING = ("Cache-Control", "Referrer-Policy", "X-Content-Type-Options", "X-Frame-Options", "Content-Security-Policy")


def reset(port: int, method: str, target: str, headers: dict[str, str], skip_host: bool, body: bytes, log: str) -> int:
    lines = [f"{method} {target} HTTP/1.0"]
    if not skip_host:
        lines.append(f"Host: {LOOPBACK}:{port}")
    lines += [f"{name}: {value}" for name, value in headers.items()] + [f"Content-Length: {len(body)}", "", ""]
    with socket.create_connection((LOOPBACK, port), timeout=10) as sock:
        sock.sendall("\r\n".join(lines).encode("ascii") + body)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not Path(log).read_text().strip():
            time.sleep(0.02)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    print("reset")
    return 0


def main(argv: list[str]) -> int:
    port, method, target, *rest = argv
    headers: dict[str, str] = {}
    body = None
    out = None
    skip_host = False
    reset_after = None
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
        elif flag == "--reset-after":
            reset_after = rest.pop(0)
    skip_host = skip_host or "Host" in headers
    if reset_after:
        return reset(int(port), method, target, headers, skip_host, body or b"", reset_after)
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
