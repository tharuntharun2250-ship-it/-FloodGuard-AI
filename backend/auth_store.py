"""Persistence backends for authentication data."""

from __future__ import annotations

import os
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Optional


class UsernameAlreadyExists(Exception):
    """Raised when a username is already registered."""


class AuthStore:
    """Store users and hashed session tokens in SQLite or MongoDB.

    An explicitly supplied MongoDB URI is always used; failures never trigger
    a SQLite fallback. SQLite is the local default.
    """

    def __init__(
        self,
        mongodb_uri: Optional[str] = None,
        sqlite_path: Optional[os.PathLike[str] | str] = None,
        mongo_client: Any = None,
    ) -> None:
        self._sqlite_path = Path(sqlite_path) if sqlite_path is not None else (
            Path(__file__).resolve().parent / ".cache" / "auth.sqlite3"
        )
        self._client = None
        self._db = None

        if mongodb_uri is None:
            self._initialize_sqlite()
        else:
            self._initialize_mongo(mongodb_uri, mongo_client)

    @classmethod
    def from_environment(cls) -> "AuthStore":
        """Select MongoDB only when MONGODB_URI is configured."""
        uri = os.environ.get("MONGODB_URI")
        return cls(mongodb_uri=uri if uri else None)

    def _initialize_sqlite(self) -> None:
        self._sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL COLLATE NOCASE,
                    password_hash TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS users_username_unique
                    ON users(username COLLATE NOCASE);
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS sessions_token_hash_unique
                    ON sessions(token_hash);
                CREATE TABLE IF NOT EXISTS user_records (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS user_records_owner_kind_created
                    ON user_records(user_id, kind, created_at);
                """
            )

    def _initialize_mongo(self, uri: str, mongo_client: Any) -> None:
        try:
            if mongo_client is None:
                try:
                    from pymongo import MongoClient
                except ImportError:
                    raise RuntimeError(
                        "MONGODB_URI is configured but PyMongo is not installed"
                    ) from None
                mongo_client = MongoClient(uri, serverSelectionTimeoutMS=5000)
            mongo_client.admin.command("ping")
            database = mongo_client.get_default_database(default="floodguard")
            database.users.create_index("username", unique=True, name="users_username_unique")
            database.sessions.create_index(
                "token_hash", unique=True, name="sessions_token_hash_unique"
            )
            database.sessions.create_index(
                "expires_at", expireAfterSeconds=0, name="sessions_expiry"
            )
            database.records.create_index(
                [("user_id", 1), ("kind", 1), ("created_at", -1)],
                name="records_owner_kind_created",
            )
        except RuntimeError:
            if mongo_client is not None:
                mongo_client.close()
            raise
        except Exception as error:
            import logging
            logging.error(
                "MONGO ERROR: %s | code=%s",
                type(error).__name__,
                getattr(error, "code", None),
            )
            if mongo_client is not None:
                try:
                    mongo_client.close()
                except Exception:
                    pass
            raise RuntimeError("Could not initialize the configured MongoDB backend") from None

        self._client = mongo_client
        self._db = database

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        with self._connection_for_path(self._sqlite_path) as connection:
            yield connection

    @classmethod
    @contextmanager
    def _connection_for_path(
        cls, path: Path
    ) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(str(path), timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def create_user(self, username: str, password_hash: str) -> dict[str, str]:
        user = {"id": uuid.uuid4().hex, "username": username, "password_hash": password_hash}
        if self._db is not None:
            try:
                self._db.users.insert_one(user.copy())
            except Exception as error:
                if error.__class__.__name__ == "DuplicateKeyError":
                    raise UsernameAlreadyExists from None
                raise
            return user

        try:
            with self._connection_for_path(self._sqlite_path) as connection:
                connection.execute(
                    "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
                    (user["id"], user["username"], user["password_hash"]),
                )
        except sqlite3.IntegrityError:
            raise UsernameAlreadyExists from None
        return user

    def get_user_by_username(self, username: str) -> Optional[dict[str, str]]:
        if self._db is not None:
            user = self._db.users.find_one({"username": username})
            return self._normalize_user(user)
        with self._connection_for_path(self._sqlite_path) as connection:
            row = connection.execute(
                "SELECT id, username, password_hash FROM users WHERE username = ? COLLATE NOCASE",
                (username,),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_user_by_id(self, user_id: str) -> Optional[dict[str, str]]:
        if self._db is not None:
            user = self._db.users.find_one({"id": user_id})
            return self._normalize_user(user)
        with self._connection_for_path(self._sqlite_path) as connection:
            row = connection.execute(
                "SELECT id, username, password_hash FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def create_session(self, token_hash: str, user_id: str, expires_at: int) -> None:
        if self._db is not None:
            self._db.sessions.insert_one(
                {
                    "token_hash": token_hash,
                    "user_id": user_id,
                    "expires_at": datetime.fromtimestamp(expires_at, timezone.utc),
                }
            )
            return
        with self._connection_for_path(self._sqlite_path) as connection:
            connection.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (token_hash, user_id, expires_at),
            )

    def get_session(self, token_hash: str) -> Optional[dict[str, Any]]:
        if self._db is not None:
            session = self._db.sessions.find_one({"token_hash": token_hash})
            if session is None:
                return None
            expires_at = session["expires_at"]
            if isinstance(expires_at, datetime):
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                expires_at = int(expires_at.timestamp())
            return {
                "token_hash": session["token_hash"],
                "user_id": session["user_id"],
                "expires_at": int(expires_at),
            }
        with self._connection_for_path(self._sqlite_path) as connection:
            row = connection.execute(
                "SELECT token_hash, user_id, expires_at FROM sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        return dict(row) if row is not None else None

    def delete_session(self, token_hash: str) -> bool:
        if self._db is not None:
            result = self._db.sessions.delete_one({"token_hash": token_hash})
            return result.deleted_count > 0
        with self._connection_for_path(self._sqlite_path) as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
            )
            return cursor.rowcount > 0

    def update_password_hash(self, user_id: str, password_hash: str) -> bool:
            if self._db is not None:
                result = self._db.users.update_one(
                    {"id": user_id}, {"$set": {"password_hash": password_hash}}
                )
                return result.modified_count > 0
            with self._connection_for_path(self._sqlite_path) as connection:
                cursor = connection.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (password_hash, user_id),
                )
            return cursor.rowcount > 0

    def delete_sessions_for_user(self, user_id: str) -> None:
            if self._db is not None:
                self._db.sessions.delete_many({"user_id": user_id})
                return
            with self._connection_for_path(self._sqlite_path) as connection:
                connection.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    def create_record(
            self,
            user_id: str,
            kind: str,
            title: str,
            created_at: str,
            payload: dict[str, Any],
    ) -> dict[str, Any]:
            record = {
                "id": uuid.uuid4().hex,
                "user_id": user_id,
                "kind": kind,
                "title": title,
                "created_at": created_at,
                "payload": payload,
            }
            if self._db is not None:
                self._db.records.insert_one(record.copy())
                return {key: value for key, value in record.items() if key != "user_id"}
            with self._connection_for_path(self._sqlite_path) as connection:
                connection.execute(
                    "INSERT INTO user_records (id, user_id, kind, title, created_at, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        record["id"],
                        user_id,
                        kind,
                        title,
                        created_at,
                        json.dumps(payload, separators=(",", ":"), allow_nan=False),
                    ),
                )
            return {key: value for key, value in record.items() if key != "user_id"}

    def list_records(self, user_id: str, kind: str | None = None) -> list[dict[str, Any]]:
            if self._db is not None:
                query: dict[str, Any] = {"user_id": user_id}
                if kind is not None:
                    query["kind"] = kind
                records = self._db.records.find(query).sort("created_at", -1).limit(200)
                return [
                    {key: value for key, value in record.items() if key not in {"_id", "user_id"}}
                    for record in records
                ]
            with self._connection_for_path(self._sqlite_path) as connection:
                if kind is None:
                    rows = connection.execute(
                        "SELECT id, kind, title, created_at, payload FROM user_records "
                        "WHERE user_id = ? ORDER BY created_at DESC LIMIT 200",
                        (user_id,),
                    ).fetchall()
                else:
                    rows = connection.execute(
                        "SELECT id, kind, title, created_at, payload FROM user_records "
                        "WHERE user_id = ? AND kind = ? ORDER BY created_at DESC LIMIT 200",
                        (user_id, kind),
                    ).fetchall()
            return [
                {
                    "id": row["id"],
                    "kind": row["kind"],
                    "title": row["title"],
                    "created_at": row["created_at"],
                    "payload": json.loads(row["payload"]),
                }
                for row in rows
            ]

    def delete_record(self, user_id: str, record_id: str) -> bool:
            if self._db is not None:
                result = self._db.records.delete_one({"id": record_id, "user_id": user_id})
                return result.deleted_count > 0
            with self._connection_for_path(self._sqlite_path) as connection:
                cursor = connection.execute(
                    "DELETE FROM user_records WHERE id = ? AND user_id = ?",
                    (record_id, user_id),
                )
            return cursor.rowcount > 0

    @staticmethod
    def _normalize_user(user: Any) -> Optional[dict[str, str]]:
        if user is None:
            return None
        return {
            "id": str(user["id"]),
            "username": str(user["username"]),
            "password_hash": str(user["password_hash"]),
        }

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._db = None
