from __future__ import annotations

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

import server as backend_server
from auth import AuthService
from auth_store import AuthStore
from server import RequestHandler


class AuthHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = AuthStore(sqlite_path=Path(self.temp_dir.name) / "accounts.sqlite3")
        self.service = AuthService(self.store)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), RequestHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.service_patch = patch.object(
            backend_server, "_auth_service_instance", self.service
        )
        self.service_patch.start()
        self.connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=5
        )

    def tearDown(self):
        backend_server._login_attempts.pop("127.0.0.1", None)
        self.connection.close()
        self.service_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.store.close()
        self.temp_dir.cleanup()

    def _request(self, method, path, payload=None, cookie=None):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        self.connection.request(method, path, body=body, headers=headers)
        response = self.connection.getresponse()
        response_body = response.read()
        return response, response_body

    def test_register_login_session_lookup_and_logout(self):
        credentials = {
            "username": "http_test_user",
            "password": "valid test passphrase 2048",
        }
        response, body = self._request("POST", "/api/auth/register", credentials)
        self.assertEqual(response.status, 201)
        registered = json.loads(body)
        self.assertEqual(set(registered["user"]), {"id", "username"})
        cookie = SimpleCookie()
        cookie.load(response.getheader("Set-Cookie"))
        raw_cookie = f"{backend_server.AUTH_COOKIE_NAME}={cookie[backend_server.AUTH_COOKIE_NAME].value}"
        self.assertIn("HttpOnly", response.getheader("Set-Cookie"))
        self.assertEqual(len(cookie[backend_server.AUTH_COOKIE_NAME].value.split(".")), 3)

        response, body = self._request("GET", "/api/auth/me", cookie=raw_cookie)
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(body)["user"], registered["user"])

        response, _ = self._request(
            "POST",
            "/api/auth/login",
            {"username": credentials["username"], "password": "wrong password"},
        )
        self.assertEqual(response.status, 401)

        response, _ = self._request("POST", "/api/auth/logout", {}, raw_cookie)
        self.assertEqual(response.status, 200)
        self.assertIn("Max-Age=0", response.getheader("Set-Cookie"))

        response, body = self._request("GET", "/api/auth/me")
        self.assertEqual(response.status, 401)
        self.assertIsNone(json.loads(body)["user"])

    def test_password_change_rotates_cookie_and_revokes_old_session(self):
        credentials = {
            "username": "password_http",
            "password": "valid test passphrase 2048",
        }
        response, _ = self._request("POST", "/api/auth/register", credentials)
        first_cookie = SimpleCookie()
        first_cookie.load(response.getheader("Set-Cookie"))
        old_raw_cookie = (
            f"{backend_server.AUTH_COOKIE_NAME}="
            f"{first_cookie[backend_server.AUTH_COOKIE_NAME].value}"
        )
        response, body = self._request(
            "POST",
            "/api/auth/change-password",
            {
                "current_password": credentials["password"],
                "new_password": "another valid passphrase 4200",
            },
            old_raw_cookie,
        )
        self.assertEqual(response.status, 200)
        new_cookie = SimpleCookie()
        new_cookie.load(response.getheader("Set-Cookie"))
        new_raw_cookie = (
            f"{backend_server.AUTH_COOKIE_NAME}="
            f"{new_cookie[backend_server.AUTH_COOKIE_NAME].value}"
        )

        response, _ = self._request("GET", "/api/auth/me", cookie=old_raw_cookie)
        self.assertEqual(response.status, 401)
        response, _ = self._request("GET", "/api/auth/me", cookie=new_raw_cookie)
        self.assertEqual(response.status, 200)
        self.assertIsNotNone(
            self.service.authenticate_user("password_http", "another valid passphrase 4200")
        )

    def test_private_records_are_isolated_and_not_available_without_login(self):
        response, _ = self._request(
            "POST",
            "/api/auth/register",
            {"username": "record_alice", "password": "valid test passphrase 2048"},
        )
        alice_cookie = SimpleCookie()
        alice_cookie.load(response.getheader("Set-Cookie"))
        alice_token = alice_cookie[backend_server.AUTH_COOKIE_NAME].value
        alice_raw_cookie = f"{backend_server.AUTH_COOKIE_NAME}={alice_token}"

        response, body = self._request(
            "POST",
            "/api/user/records",
            {
                "kind": "rainfall_analysis",
                "title": "Chennai rainfall",
                "payload": {"source": "NASA IMERG"},
            },
            alice_raw_cookie,
        )
        self.assertEqual(response.status, 201)
        record_id = json.loads(body)["record"]["id"]

        response, _ = self._request("GET", "/api/user/records")
        self.assertEqual(response.status, 401)

        response, _ = self._request(
            "POST",
            "/api/auth/register",
            {"username": "record_bob", "password": "valid test passphrase 2040"},
        )
        bob_cookie = SimpleCookie()
        bob_cookie.load(response.getheader("Set-Cookie"))
        bob_raw_cookie = (
            f"{backend_server.AUTH_COOKIE_NAME}={bob_cookie[backend_server.AUTH_COOKIE_NAME].value}"
        )
        response, body = self._request("GET", "/api/user/records", cookie=bob_raw_cookie)
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(body)["records"], [])

        response, _ = self._request(
            "DELETE", f"/api/user/records/{record_id}", cookie=bob_raw_cookie
        )
        self.assertEqual(response.status, 404)
        response, body = self._request("GET", "/api/user/records", cookie=alice_raw_cookie)
        self.assertEqual(response.status, 200)
        self.assertEqual(len(json.loads(body)["records"]), 1)

    def test_login_rate_limit_rejects_repeated_failures(self):
        for _ in range(backend_server.LOGIN_RATE_LIMIT):
            response, _ = self._request(
                "POST",
                "/api/auth/login",
                {"username": "unknown_user", "password": "valid test passphrase 2048"},
            )
            self.assertEqual(response.status, 401)
        response, body = self._request(
            "POST",
            "/api/auth/login",
            {"username": "unknown_user", "password": "valid test passphrase 2048"},
        )
        self.assertEqual(response.status, 429)
        self.assertGreater(int(response.getheader("Retry-After")), 0)
        self.assertIn("Too many", json.loads(body)["error"])

    def test_prediction_api_requires_auth_and_rejects_disabled_model(self):
        response, _ = self._request("POST", "/api/model/predict", {"features": {}})
        self.assertEqual(response.status, 401)

        response, _ = self._request(
            "POST",
            "/api/auth/register",
            {"username": "model_user", "password": "valid test passphrase 2048"},
        )
        cookie = SimpleCookie()
        cookie.load(response.getheader("Set-Cookie"))
        raw_cookie = (
            f"{backend_server.AUTH_COOKIE_NAME}={cookie[backend_server.AUTH_COOKIE_NAME].value}"
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"FLOOD_MODEL_DIRECTORY": directory}):
                response, body = self._request(
                    "POST",
                    "/api/model/predict",
                    {"features": {"rainfall_24h_mm": 4.0}},
                    raw_cookie,
                )
        self.assertEqual(response.status, 503)
        self.assertIn("disabled", json.loads(body)["error"].lower())

    def test_cross_origin_account_mutation_is_rejected(self):
        body = json.dumps({
            "username": "origin_test_user",
            "password": "valid test passphrase 2048",
        }).encode("utf-8")
        self.connection.request(
            "POST",
            "/api/auth/register",
            body=body,
            headers={
                "Content-Type": "application/json",
                "Origin": "https://not-allowed.example",
            },
        )
        response = self.connection.getresponse()
        response.read()

        self.assertEqual(response.status, 403)
        self.assertIsNone(self.service.authenticate_user("origin_test_user", "valid test passphrase 2048"))


if __name__ == "__main__":
    unittest.main()
