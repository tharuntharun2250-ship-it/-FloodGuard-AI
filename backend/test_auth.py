import hashlib
import tempfile
import unittest
from pathlib import Path

from auth import AuthService, _hash_password, _verify_password
from auth_store import AuthStore


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "auth.sqlite3"
        self.store = AuthStore(sqlite_path=self.database_path)
        self.now = 1_700_000_000
        self.service = AuthService(self.store, clock=lambda: self.now)

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_password_hash_is_scrypt_salted_and_verified(self):
        password = "correct horse battery staple"
        encoded = _hash_password(password)
        self.assertTrue(encoded.startswith("scrypt$"))
        self.assertNotEqual(encoded, _hash_password(password))
        self.assertTrue(_verify_password(password, encoded))
        self.assertFalse(_verify_password("incorrect password", encoded))

    def test_registration_validation_and_invalid_credentials(self):
        with self.assertRaises(ValueError):
            self.service.register_user("ab", "correct horse battery staple")
        with self.assertRaises(ValueError):
            self.service.register_user("valid_user", "short")
        identity = self.service.register_user("Valid_User", "correct horse battery staple")
        self.assertEqual(identity, {"id": identity["id"], "username": "valid_user"})
        self.assertIsNone(self.service.authenticate_user("valid_user", "wrong password"))
        self.assertIsNone(self.service.authenticate_user("missing_user", "correct horse battery staple"))
        self.assertEqual(
            self.service.authenticate_user("VALID_USER", "correct horse battery staple"),
            identity,
        )

    def test_jwt_secret_requires_at_least_32_bytes(self):
        with self.assertRaisesRegex(ValueError, "at least 32 bytes"):
            AuthService(self.store, jwt_secret="too-short")

    def test_session_token_is_only_stored_as_hash_and_expires(self):
        identity = self.service.register_user("session_user", "correct horse battery staple")
        raw_token = self.service.create_session(identity["id"], ttl_seconds=10)
        expected_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
        stored = self.store.get_session(expected_hash)
        self.assertIsNotNone(stored)
        self.assertEqual(stored["token_hash"], expected_hash)
        self.assertNotEqual(stored["token_hash"], raw_token)
        self.assertEqual(self.service.get_session(raw_token), identity)
        self.now += 10
        self.assertIsNone(self.service.get_session(raw_token))
        self.assertIsNone(self.store.get_session(expected_hash))

    def test_jwt_signature_is_verified_and_tampering_is_rejected(self):
        identity = self.service.register_user("jwt_user", "correct horse battery staple")
        token = self.service.create_session(identity["id"])
        self.assertEqual(len(token.split(".")), 3)
        self.assertEqual(self.service.get_session(token), identity)
        altered = token[:-1] + ("A" if token[-1] != "A" else "B")
        self.assertIsNone(self.service.get_session(altered))

    def test_password_change_invalidates_sessions_and_accepts_new_password(self):
        identity = self.service.register_user("password_user", "correct horse battery staple")
        token = self.service.create_session(identity["id"])

        self.service.change_password(
            identity["id"],
            "correct horse battery staple",
            "a stronger replacement password",
        )

        self.assertIsNone(self.service.get_session(token))
        self.assertIsNone(
            self.service.authenticate_user("password_user", "correct horse battery staple")
        )
        self.assertEqual(
            self.service.authenticate_user("password_user", "a stronger replacement password"),
            identity,
        )

    def test_password_change_rejects_wrong_current_password(self):
        identity = self.service.register_user("wrong_current", "correct horse battery staple")
        with self.assertRaisesRegex(ValueError, "Current password is incorrect"):
            self.service.change_password(
                identity["id"], "wrong current password", "a stronger replacement password"
            )

    def test_saved_records_are_scoped_to_the_owner(self):
        first = self.service.register_user("record_owner_one", "correct horse battery staple")
        second = self.service.register_user("record_owner_two", "correct horse battery staple")
        record = self.service.create_record(
            first["id"],
            "rainfall_analysis",
            "Chennai",
            "2026-12-24T00:00:00Z",
            {"accumulation_mm": 4.5},
        )

        self.assertEqual(self.service.list_records(first["id"]), [record])
        self.assertEqual(self.service.list_records(second["id"]), [])
        self.assertFalse(self.service.delete_record(second["id"], record["id"]))
        self.assertTrue(self.service.delete_record(first["id"], record["id"]))

    def test_sqlite_persists_users_and_sessions_between_store_instances(self):
        identity = self.service.register_user("persistent", "correct horse battery staple")
        raw_token = self.service.create_session(identity["id"])
        self.store.close()
        self.store = AuthStore(sqlite_path=self.database_path)
        self.service = AuthService(self.store, clock=lambda: self.now)
        self.assertEqual(
            self.service.authenticate_user("persistent", "correct horse battery staple"),
            identity,
        )
        self.assertEqual(self.service.get_session(raw_token), identity)

    def test_revoke_session_only_removes_matching_token(self):
        identity = self.service.register_user("revoke_user", "correct horse battery staple")
        raw_token = self.service.create_session(identity["id"])
        self.assertFalse(self.service.revoke_session("not-a-real-token"))
        self.assertTrue(self.service.revoke_session(raw_token))
        self.assertIsNone(self.service.get_session(raw_token))


if __name__ == "__main__":
    unittest.main()
