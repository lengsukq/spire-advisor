"""Transport policy tests (no model or torch dependency)."""
import hashlib
import json
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud_server import Accounts, CloudServer, DeadlineReader
from protocol import encode_request, read_message, write_message


class AccountsTests(unittest.TestCase):
    def setUp(self):
        self.token = "a" * 48
        self.accounts = Accounts({"alice": hashlib.sha256(self.token.encode()).hexdigest()},
                                 connections=1, rate=0, burst=2)

    def test_authentication_and_connection_limit(self):
        self.assertEqual(self.accounts.authenticate(self.token), "alice")
        self.assertIsNone(self.accounts.authenticate("b" * 48))
        self.assertIsNone(self.accounts.authenticate(None))
        self.assertTrue(self.accounts.enter("alice"))
        self.assertFalse(self.accounts.enter("alice"))
        self.accounts.leave("alice")
        self.assertTrue(self.accounts.enter("alice"))

    def test_account_rate_limit(self):
        self.assertTrue(self.accounts.consume("alice"))
        self.assertTrue(self.accounts.consume("alice"))
        self.assertFalse(self.accounts.consume("alice"))

    def test_duplicate_credentials(self):
        digest = hashlib.sha256(self.token.encode()).hexdigest()
        with self.assertRaises(ValueError):
            Accounts({"alice": digest, "bob": digest})

    def test_expired_deadline(self):
        with self.assertRaises(TimeoutError):
            DeadlineReader(None, -1).recv_into(bytearray(4))


class FakeEngine:
    def __init__(self):
        self.games = {}

    def handle_request(self, header, frame):
        op = header["op"]
        if op == "infer":
            game = header["game"]
            self.games[game] = self.games.get(game, 0) + 1
            return {"ok": True, "count": self.games[game]}
        if op == "reset":
            self.games.pop(header["game"], None)
        return {"ok": True}


@unittest.skipUnless(shutil.which("openssl"), "openssl required for TLS integration test")
class TransportTests(unittest.TestCase):
    def test_tls_auth_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = Path(tmp)/"cert.pem", Path(tmp)/"key.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-days", "1", "-subj", "/CN=localhost",
                            "-keyout", str(key), "-out", str(cert)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_context.load_cert_chain(cert, key)
            client_context = ssl.create_default_context(cafile=str(cert))
            tokens = {"alice": "a"*48, "bob": "b"*48}
            hashes = {name: hashlib.sha256(token.encode()).hexdigest()
                      for name, token in tokens.items()}
            with CloudServer(("127.0.0.1", 0), server_context, Accounts(hashes),
                             FakeEngine, "model.pt", max_games=1) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()

                def connect():
                    return client_context.wrap_socket(
                        socket.create_connection(server.server_address, timeout=3),
                        server_hostname="localhost")

                def call(sock, **header):
                    write_message(sock, encode_request(header))
                    return json.loads(read_message(sock))

                try:
                    with connect() as denied:
                        self.assertEqual(call(denied, op="hello", token="bad")["error"],
                                         "authentication_failed")
                    with connect() as alice, connect() as bob:
                        self.assertTrue(call(alice, op="hello", token=tokens["alice"])["ok"])
                        self.assertTrue(call(bob, op="hello", token=tokens["bob"])["ok"])
                        self.assertEqual(call(alice, op="infer", game="same", id=1)["count"], 1)
                        self.assertEqual(call(alice, op="infer", game="same", id=2)["count"], 2)
                        self.assertEqual(call(bob, op="infer", game="same", id=1)["count"], 1)
                        self.assertEqual(call(alice, op="reload", ckpt="/etc/passwd")["error"],
                                         "operation_not_allowed")
                        self.assertEqual(call(alice, op="select_model", model="../bad.pt")["error"],
                                         "model_not_available")
                        self.assertEqual(call(alice, op="infer", game="other", id=3)["error"],
                                         "game_limit")
                        self.assertTrue(call(alice, op="reset", game="same")["ok"])
                        self.assertEqual(call(bob, op="infer", game="same", id=2)["count"], 2)
                finally:
                    server.shutdown()
                    worker.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
