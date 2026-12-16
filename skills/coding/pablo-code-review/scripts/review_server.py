"""The loopback server behind `code_review.py serve`: one page, one posting answer, then it ends.

The module knows nothing of reviews: the page is a file it reads on every GET and the posting is a function handed to
`run`. It never imports code_review.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import socket
import socketserver
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

LOOPBACK = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))
MAX_BODY = 1 << 20
SOCKET_TIMEOUT = 10
POST_PATH = "/post"
HARDENING = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
}


@dataclass(frozen=True)
class Session:
    token: str
    port: int
    page: Path


def same(given: str | None, wanted: str) -> bool:
    return given is not None and hmac.compare_digest(given.encode("utf-8"), wanted.encode("utf-8"))


def check_request(session: Session, method: str, target: str, headers: Mapping[str, str]) -> int | None:
    """None when the request may be served, else the status that refuses it; header names are in their canonical case."""
    if method not in ("GET", "POST"):
        return 405
    url = urlsplit(target)
    if url.path != ("/" if method == "GET" else POST_PATH):
        return 404
    if method == "GET":
        given = parse_qs(url.query).get("token", [None])[0]
        return None if same(given, session.token) else 403
    origin = f"{LOOPBACK}:{session.port}"
    if headers.get("Host") != origin or headers.get("Origin") != f"http://{origin}":
        return 403
    if not same(headers.get("X-Postit-Token"), session.token):
        return 403
    if (headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
        return 415
    length = headers.get("Content-Length") or "0"
    return None if length.isascii() and length.isdigit() and int(length) <= MAX_BODY else 413


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = SOCKET_TIMEOUT

    def log_message(self, format: str, *args: object) -> None:
        pass

    def end_headers(self) -> None:
        for name, value in HARDENING.items():
            self.send_header(name, value)
        super().end_headers()

    def reply(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status: int, doc: dict) -> None:
        self.reply(status, json.dumps(doc).encode("utf-8"), "application/json")

    def handle_one(self) -> None:
        server = self.server
        refused = check_request(server.session, self.command, self.path, self.headers)
        if refused == 403:
            self.reply_json(403, {"status": "forbidden"})
        elif refused is not None:
            self.reply(refused, b"", "text/plain")
        elif self.command == "GET":
            self.reply(200, server.session.page.read_bytes(), "text/html; charset=utf-8")
        else:
            status, doc = server.submit(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            if status == 200:
                server.answer = doc
            try:
                self.reply_json(status, doc)
            except OSError:
                pass

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = handle_one


class LoopbackServer(HTTPServer):
    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def bind() -> HTTPServer:
    """A server listening on a free loopback port; `run` gives it the session and the posting."""
    return LoopbackServer((LOOPBACK, 0), Handler)


def run(server: HTTPServer, session: Session, submit: Callable[[bytes], tuple[int, dict]], timeout: float) -> dict | None:
    """Serve one request at a time until a posting is answered or the timeout passes; return the answer, or None."""
    server.session, server.submit, server.answer = session, submit, None
    server.timeout = 1
    deadline = time.monotonic() + timeout
    try:
        while server.answer is None and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    return server.answer


def detach() -> int:
    """Fork: 0 in the child, which leaves the session of the caller and drops its three standard streams, else the child pid."""
    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid:
        return pid
    os.setsid()
    null = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(null, stream)
    if null > 2:
        os.close(null)
    return 0


def open_page(url: str) -> None:
    subprocess.run(["open", url], check=True, capture_output=True)
