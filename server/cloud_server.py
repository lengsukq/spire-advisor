"""Authenticated TLS transport for the original SpireAdvisor engine.

Phase 1: one trusted, administrator-selected checkpoint shared by isolated
connection-local engines. No client-controlled checkpoint loading.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import socket
import socketserver
import ssl
import threading
import time
from pathlib import Path

from protocol import decode_request, encode_response, read_message, write_message, WireError

LOG = logging.getLogger("spire.cloud")
OPS = frozenset(("hello", "infer", "reset", "list_models", "select_model"))
MAX_REQUEST = 512 * 1024


class DeadlineReader:
    def __init__(self, sock, seconds):
        self.sock = sock
        self.deadline = time.monotonic() + seconds

    def recv_into(self, buf):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("message deadline")
        self.sock.settimeout(remaining)
        return self.sock.recv_into(buf)


class Accounts:
    """Fixed account configuration; hashes only, no raw tokens retained."""
    def __init__(self, hashes, connections=2, rate=15, burst=30):
        if not hashes or not all(isinstance(k, str) and k and
                                 isinstance(v, str) and len(v) == 64 and
                                 all(c in "0123456789abcdef" for c in v)
                                 for k, v in hashes.items()):
            raise ValueError("invalid account SHA-256 configuration")
        if len(set(hashes.values())) != len(hashes):
            raise ValueError("duplicate account credential")
        self.hashes = dict(hashes)
        self.limit = connections
        self.rate = rate
        self.burst = burst
        self.lock = threading.Lock()
        self.active = {}
        self.buckets = {}

    def authenticate(self, token):
        if not isinstance(token, str) or not 32 <= len(token) <= 512:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        match = None
        for name, expected in self.hashes.items():
            if hmac.compare_digest(digest, expected):
                match = name
        return match

    def enter(self, account):
        with self.lock:
            count = self.active.get(account, 0)
            if count >= self.limit:
                return False
            self.active[account] = count + 1
            return True

    def leave(self, account):
        with self.lock:
            self.active[account] -= 1

    def consume(self, account):
        with self.lock:
            now = time.monotonic()
            credits, last = self.buckets.get(account, (self.burst, now))
            credits = min(self.burst, credits + (now - last) * self.rate)
            allowed = credits >= 1
            self.buckets[account] = (credits - int(allowed), now)
            return allowed


class CloudServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, context, accounts, engine_factory,
                 model_id, max_connections=8, idle_seconds=120, max_games=4):
        self.context = context
        self.accounts = accounts
        self.engine_factory = engine_factory
        self.model_id = model_id
        self.idle_seconds = idle_seconds
        self.max_games = max_games
        self.slots = threading.BoundedSemaphore(max_connections)
        # Serialize all accesses to the shared LoadedModel, including lazy caches.
        self.inference = threading.Lock()
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        LOG.warning("connection failed")


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        server = self.server
        account = None
        try:
            self.request.settimeout(8)
            with server.context.wrap_socket(self.request, server_side=True) as sock:
                def receive(seconds):
                    raw = read_message(DeadlineReader(sock, seconds), max_bytes=MAX_REQUEST)
                    return None if raw is None else decode_request(raw)

                def send(result):
                    sock.settimeout(10)
                    write_message(sock, encode_response(result))

                first = receive(8)
                if first is None:
                    return
                header, frame = first
                candidate = server.accounts.authenticate(header.pop("token", None))
                if header.get("op") != "hello" or frame or candidate is None:
                    send({"ok": False, "error": "authentication_failed"})
                    return
                if not server.accounts.enter(candidate):
                    send({"ok": False, "error": "connection_limit"})
                    return
                account = candidate
                with server.inference:
                    engine = server.engine_factory()
                    hello = engine.handle_request(header, frame)
                send(hello)
                while True:
                    item = receive(server.idle_seconds)
                    if item is None:
                        return
                    header, frame = item
                    op = header.get("op")
                    req_id = header.get("id")

                    def error(code):
                        result = {"ok": False, "error": code}
                        if type(req_id) is int:
                            result["id"] = req_id
                        send(result)

                    if not server.accounts.consume(account):
                        error("rate_limit")
                        continue
                    if not isinstance(op, str) or op not in OPS:
                        error("operation_not_allowed")
                        continue
                    if op == "select_model":
                        selector = header.get("model")
                        if not isinstance(selector, str) or selector not in ("auto", server.model_id):
                            error("model_not_available")
                            continue
                    if op in ("infer", "reset"):
                        game = header.get("game")
                        if not isinstance(game, str) or not 1 <= len(game) <= 128:
                            error("invalid_game")
                            continue
                        if op == "infer" and game not in engine.games and len(engine.games) >= server.max_games:
                            error("game_limit")
                            continue
                    if not server.inference.acquire(timeout=5):
                        error("server_busy")
                        continue
                    started = time.monotonic()
                    try:
                        result = engine.handle_request(header, frame)
                    except Exception:
                        result = {"ok": False, "error": "request_failed"}
                        if type(req_id) is int:
                            result["id"] = req_id
                    finally:
                        server.inference.release()
                    if op == "infer":
                        LOG.info("infer duration_ms=%.1f ok=%s", (time.monotonic()-started)*1000,
                                 bool(result.get("ok")))
                    send(result)
        except (OSError, WireError, ValueError, RecursionError):
            LOG.info("connection closed")
        finally:
            if account is not None:
                server.accounts.leave(account)


def main():
    import torch
    from infer import AdvisorEngine, load_model

    logging.basicConfig(level=logging.INFO)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    root = Path(os.environ.get("SPIRE_MODELS_DIR", "/models")).resolve()
    name = os.environ["SPIRE_MODEL"]
    if Path(name).name != name or not name.endswith(".pt"):
        raise ValueError("SPIRE_MODEL must be a checkpoint filename")
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("checkpoint outside model directory")
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if not hmac.compare_digest(digest.hexdigest(), os.environ["SPIRE_MODEL_SHA256"]):
        raise ValueError("checkpoint integrity check failed")
    accounts = Accounts(json.loads(Path(os.environ["SPIRE_ACCOUNTS_FILE"]).read_text()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(os.environ["SPIRE_TLS_CERT"], os.environ["SPIRE_TLS_KEY"])
    model = load_model(path, device=torch.device("cpu"), weights="ema")

    def factory():
        return AdvisorEngine.from_loaded_model(model, allow_auto_switch=False)

    with CloudServer(("0.0.0.0", int(os.environ.get("SPIRE_PORT", "7091"))),
                     context, accounts, factory, name) as server:
        LOG.info("TLS inference ready")
        server.serve_forever()


if __name__ == "__main__":
    main()
