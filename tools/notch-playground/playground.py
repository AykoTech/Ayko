#!/usr/bin/env python3
"""Playground del canale AykoNotch.

Serve una pagina locale su http://127.0.0.1:8765 e fa da proxy verso il canale
(che rifiuta richieste con header Origin, quindi il browser non puo' chiamarlo
direttamente). Uso: python tools/notch-playground/playground.py
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DISCOVERY = ROOT / "config" / "notch-channel.json"
PAGE = Path(__file__).with_name("playground.html")
HOST, PORT = "127.0.0.1", 8765


def discovery():
    try:
        return json.loads(DISCOVERY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def forward(path: str, body: bytes) -> tuple[int, dict]:
    info = discovery()
    if not info or not info.get("token"):
        return 503, {"error": "channel_not_ready", "hint": "Avvia AYKO/AykoNotch e riprova."}
    url = f"http://127.0.0.1:{int(info.get('port', 45999))}{path}"
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            raw = response.read().decode("utf-8") or "{}"
            try:
                return response.status, json.loads(raw)
            except ValueError:
                return response.status, {"raw": raw}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8") or "{}"
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw}
    except OSError as exc:
        return 502, {"error": "channel_unreachable", "detail": str(exc)}


class Handler(BaseHTTPRequestHandler):
    server_version = "AykoNotchPlayground/1.0"

    def log_message(self, fmt, *args):
        print("[playground]", fmt % args)

    def _send(self, status: int, data: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, payload: dict):
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            except OSError:
                self._json(500, {"error": "page_missing"})
            return
        if self.path == "/api/discovery":
            info = discovery()
            if not info:
                self._json(200, {"running": False, "discovery": str(DISCOVERY)})
                return
            self._json(200, {"running": True, "port": info.get("port"),
                             "host": info.get("host"), "version": info.get("version"),
                             "discovery": str(DISCOVERY)})
            return
        self._json(404, {"error": "not_found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json(400, {"error": "bad_length"})
            return
        if length <= 0 or length > 256 * 1024:
            self._json(400, {"error": "empty_or_too_large"})
            return
        body = self.rfile.read(length)
        if self.path == "/api/send":
            status, payload = forward("/v2/notifications", body)
        elif self.path.startswith("/api/agent/"):
            agent = self.path.rsplit("/", 1)[-1]
            if agent not in ("claude-code", "codex", "opencode", "generic"):
                self._json(400, {"error": "unknown_agent"})
                return
            status, payload = forward(f"/v2/agents/{agent}/events", body)
        else:
            self._json(404, {"error": "not_found"})
            return
        self._json(status, payload)


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Playground AykoNotch: http://{HOST}:{PORT}")
    print(f"Discovery: {DISCOVERY}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
