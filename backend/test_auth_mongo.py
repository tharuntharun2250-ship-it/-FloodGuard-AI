import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from auth_store import AuthStore


class MongoStorageTests(unittest.TestCase):
    def test_configured_mongo_failure_does_not_create_sqlite_fallback(self):
        client = Mock()
        client.admin.command.side_effect = TimeoutError("connection unavailable")
        with tempfile.TemporaryDirectory() as directory:
            fallback_path = Path(directory) / "should-not-be-created.sqlite3"

            with self.assertRaisesRegex(RuntimeError, "configured MongoDB backend"):
                AuthStore(
                    mongodb_uri="mongodb://localhost/floodguard",
                    sqlite_path=fallback_path,
                    mongo_client=client,
                )

            self.assertFalse(fallback_path.exists())
            client.close.assert_called_once_with()

    def test_mongo_initialization_creates_unique_and_expiry_indexes(self):
        client = Mock()
        database = client.get_default_database.return_value

        AuthStore(
            mongodb_uri="mongodb://localhost/floodguard",
            mongo_client=client,
        )

        client.admin.command.assert_called_once_with("ping")
        database.users.create_index.assert_called_once_with(
            "username", unique=True, name="users_username_unique"
        )
        self.assertEqual(database.sessions.create_index.call_count, 2)
        database.records.create_index.assert_called_once_with(
            [("user_id", 1), ("kind", 1), ("created_at", -1)],
            name="records_owner_kind_created",
        )

    def test_mongo_expiry_uses_ttl_compatible_utc_datetime(self):
        client = Mock()
        database = client.get_default_database.return_value
        expiry = 1_700_000_000
        token_hash = "e" * 64
        user_id = "user-id"
        store = AuthStore(
            mongodb_uri="mongodb://localhost/floodguard",
            mongo_client=client,
        )
        try:
            store.create_session(token_hash, user_id, expiry)
            stored = database.sessions.insert_one.call_args.args[0]
            self.assertEqual(
                stored["expires_at"],
                dt.datetime.fromtimestamp(expiry, dt.timezone.utc),
            )
            database.sessions.find_one.return_value = stored

            self.assertEqual(store.get_session(token_hash)["expires_at"], expiry)
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
