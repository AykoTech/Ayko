# Percorso: src/notch/channel_server.py
"""Canale locale: HTTP su 127.0.0.1, autenticato con Bearer token.

Rotte (identiche al progetto di riferimento, con aggiunte Windows):
- POST   /reminder                      v1, compatibile
- POST   /v2/notifications              v2
- DELETE /v2/notifications/<id>         ritiro
- POST   /v2/agents/<agent>/events      eventi hook agente
- GET    /v2/health                     diagnostica (token richiesto)

Regole di sicurezza: solo loopback, Origin rifiutato (un browser non puo' usarlo), token
obbligatorio, Content-Length e Content-Type obbligatori, corpo limitato.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import socket
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import unquote, urlsplit

from .protocol import (MAX_AGENT_PAYLOAD_BYTES, MAX_PAYLOAD_BYTES, ChannelNotification,
                       PayloadError, decode_v1, decode_v2)

logger = logging.getLogger("Notch.Channel")

AGENTS = ("claude-code", "codex", "opencode", "generic")

NotificationSink = Callable[[ChannelNotification], None]
WithdrawSink = Callable[[str], None]
AgentSink = Callable[[str, bytes, Dict[str, str]], str]


class ChannelError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class ChannelServer:
    """Server del canale; start()/stop() sono idempotenti."""

    def __init__(self, host: str = "127.0.0.1", port: int = 45999, token: str = "",
                 on_notification: Optional[NotificationSink] = None,
                 on_withdraw: Optional[WithdrawSink] = None,
                 on_agent_event: Optional[AgentSink] = None,
                 discovery_path: Optional[Path] = None):
        self.host = host
        self.port = int(port)
        self.token = token or secrets.token_urlsafe(32)
        self._on_notification = on_notification or (lambda n: None)
        self._on_withdraw = on_withdraw or (lambda i: None)
        self._on_agent_event = on_agent_event or (lambda a, b, h: "ignored")
        self._discovery_path = discovery_path
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._last_error: Optional[str] = None

    # ---- ciclo di vita ----

    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    def start(self) -> bool:
        if self._httpd is not None:
            return True
        try:
            self._httpd = ThreadingHTTPServer((self.host, self.port), self._handler_class())
            self._httpd.daemon_threads = True
            self._thread = threading.Thread(target=self._httpd.serve_forever,
                                            name="AykoNotchChannel", daemon=True)
            self._thread.start()
            self._last_error = None
            self._write_discovery()
            logger.info("Canale in ascolto su http://%s:%s", self.host, self.port)
            return True
        except OSError as exc:
            self._last_error = str(exc)
            self._httpd = None
            logger.warning("Canale non avviato: %s", exc)
            return False

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except OSError:
                pass
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self._remove_discovery()

    def restart(self, port: Optional[int] = None, token: Optional[str] = None) -> bool:
        self.stop()
        if port is not None:
            self.port = int(port)
        if token is not None:
            self.token = token
        return self.start()

    # ---- discovery ----

    def discovery(self) -> Dict[str, Any]:
        return {
            "name": "AykoNotch",
            "version": 2,
            "port": self.port,
            "token": self.token,
            "host": self.host,
            "endpoint": f"http://{self.host}:{self.port}/v2/notifications",
            "agents_endpoint": f"http://{self.host}:{self.port}/v2/agents/{{agent}}/events",
            "base_url": f"http://{self.host}:{self.port}",
            "pid": os.getpid(),
            "started_at": time.time(),
        }

    def _write_discovery(self) -> None:
        if not self._discovery_path:
            return
        try:
            self._discovery_path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(self.discovery(), indent=2)
            fd, tmp = tempfile.mkstemp(prefix=".channel-", dir=str(self._discovery_path.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(data)
            os.replace(tmp, self._discovery_path)
            try:
                os.chmod(self._discovery_path, 0o600)
            except OSError:
                pass
        except OSError as exc:
            logger.warning("Discovery non scritta: %s", exc)

    def _remove_discovery(self) -> None:
        if self._discovery_path and self._discovery_path.exists():
            try:
                self._discovery_path.unlink()
            except OSError:
                pass

    # ---- handler ----

    def _handler_class(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "AykoNotch/1.0"
            sys_version = ""

            # -- log silenzioso: il canale non deve sporcare la console --
            def log_message(self, fmt, *args):  # noqa: A003
                logger.debug("HTTP %s", fmt % args)

            def handle_expect_100(self):
                # curl manda Expect: 100-continue per corpi > 1 MB (hook agenti).
                self.send_response_only(100)
                self.end_headers()
                return True

            # -- metodi --
            def do_GET(self):
                self._dispatch("GET")

            def do_POST(self):
                self._dispatch("POST")

            def do_DELETE(self):
                self._dispatch("DELETE")

            def do_PUT(self):
                self._dispatch("PUT")

            def do_PATCH(self):
                self._dispatch("PATCH")

            # -- dispatch --
            def _dispatch(self, method: str):
                try:
                    path = urlsplit(self.path).path
                    if self.headers.get("Origin") is not None:
                        raise ChannelError(403, "forbidden_origin")
                    if not self._authorized():
                        raise ChannelError(401, "unauthorized")

                    if path == "/v2/health":
                        if method != "GET":
                            raise ChannelError(405, "method_not_allowed")
                        return self._json(200, {"status": "ok", "name": "AykoNotch",
                                                "port": server.port, "uptime": time.time()})

                    if path == "/reminder":
                        if method != "POST":
                            raise ChannelError(405, "method_not_allowed")
                        body = self._body(MAX_PAYLOAD_BYTES)
                        notification = decode_v1(body)
                        server._on_notification(notification)
                        return self._json(202, {"id": notification.id, "status": "queued"})

                    if path == "/v2/notifications":
                        if method != "POST":
                            raise ChannelError(405, "method_not_allowed")
                        body = self._body(MAX_PAYLOAD_BYTES)
                        notification = decode_v2(body)
                        server._on_notification(notification)
                        return self._json(202, {"id": notification.id, "status": "queued"})

                    if path.startswith("/v2/notifications/"):
                        if method != "DELETE":
                            raise ChannelError(405, "method_not_allowed")
                        notification_id = unquote(path[len("/v2/notifications/"):])
                        if not notification_id:
                            raise ChannelError(404, "not_found")
                        server._on_withdraw(notification_id)
                        return self._json(200, {"id": notification_id, "status": "withdrawn"})

                    if path.startswith("/v2/agents/"):
                        parts = path.split("/")
                        # ["", "v2", "agents", "<agent>", "events"]
                        if len(parts) != 5 or parts[4] != "events" or parts[3] not in AGENTS:
                            raise ChannelError(404, "not_found")
                        if method != "POST":
                            raise ChannelError(405, "method_not_allowed")
                        body = self._body(MAX_AGENT_PAYLOAD_BYTES)
                        if not isinstance(json.loads(body.decode("utf-8") or "{}"), dict):
                            raise ChannelError(400, "malformed")
                        status = server._on_agent_event(parts[3], body, dict(self.headers.items()))
                        return self._json(202, {"status": status or "accepted"})

                    raise ChannelError(404, "not_found")
                except ChannelError as exc:
                    self._json(exc.status, {"error": exc.code})
                except PayloadError as exc:
                    self._json(400, exc.body())
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._json(400, {"error": "malformed"})
                except Exception as exc:  # pragma: no cover - difesa
                    logger.exception("Errore canale: %s", exc)
                    self._json(500, {"error": "internal"})

            # -- helper --
            def _authorized(self) -> bool:
                header = self.headers.get("Authorization", "")
                if not header.startswith("Bearer "):
                    return False
                return hmac.compare_digest(header[7:].strip(), server.token)

            def _body(self, limit: int) -> bytes:
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    raise ChannelError(415, "unsupported_media_type")
                length_header = self.headers.get("Content-Length")
                if length_header is None:
                    raise ChannelError(411, "length_required")
                try:
                    length = int(length_header)
                except ValueError:
                    raise ChannelError(400, "malformed")
                if length < 0:
                    raise ChannelError(400, "malformed")
                if length > limit:
                    raise ChannelError(413, "too_large")
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ChannelError(400, "malformed")
                return body

            def _json(self, status: int, payload: Dict[str, Any]):
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                self.close_connection = True

        return Handler


def port_available(host: str, port: int) -> bool:
    """True se il bind e' possibile (utile per il messaggio nelle impostazioni)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        return True
    except OSError:
        return False
