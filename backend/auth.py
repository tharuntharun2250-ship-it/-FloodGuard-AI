"""Minimal password authentication and opaque session management."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Any, Callable, Optional

if __package__:
    from .auth_store import AuthStore, UsernameAlreadyExists
else:
    from auth_store import AuthStore, UsernameAlreadyExists

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{2,31}$")
_SCRYPT_N = 1 << 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_KEY_LENGTH = 32
_MIN_PASSWORD_LENGTH = 12
_MAX_PASSWORD_LENGTH = 1024
_MAX_PASSWORD_BYTES = 4096
_MAX_SESSION_TTL = 60 * 60 * 24 * 30
_JWT_ISSUER = "floodguard"
_JWT_SECRET_MIN_BYTES = 32
_PROCESS_JWT_SECRET = secrets.token_bytes(_JWT_SECRET_MIN_BYTES)


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid token encoding")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _validate_username(username: str) -> str:
    if not isinstance(username, str) or not _USERNAME_RE.fullmatch(username):
        raise ValueError("Username must be 3-32 allowed characters")
    return username.lower()


def _password_bytes(password: str) -> bytes:
    if not isinstance(password, str) or not (
        _MIN_PASSWORD_LENGTH <= len(password) <= _MAX_PASSWORD_LENGTH
    ):
        raise ValueError("Password length is outside the allowed range")
    try:
        encoded = password.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Password contains invalid characters") from None
    if len(encoded) > _MAX_PASSWORD_BYTES:
        raise ValueError("Password length is outside the allowed range")
    return encoded


def _hash_password(password: str) -> str:
    password_data = _password_bytes(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password_data,
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_KEY_LENGTH,
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def _verify_password(password: str, encoded_hash: str) -> bool:
    try:
        password_data = _password_bytes(password)
        algorithm, n, r, p, salt_text, digest_text = encoded_hash.split("$")
        if algorithm != "scrypt":
            return False
        n_value, r_value, p_value = int(n), int(r), int(p)
        salt = base64.b64decode(salt_text, altchars=b"-_", validate=True)
        expected = base64.b64decode(digest_text, altchars=b"-_", validate=True)
        if (
            n_value != _SCRYPT_N
            or r_value != _SCRYPT_R
            or p_value != _SCRYPT_P
            or len(salt) != 16
            or len(expected) != _SCRYPT_KEY_LENGTH
        ):
            return False
        actual = hashlib.scrypt(
            password_data,
            salt=salt,
            n=n_value,
            r=r_value,
            p=p_value,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeEncodeError, AttributeError):
        return False


_DUMMY_PASSWORD_HASH = _hash_password("not-a-real-user-password")


class AuthService:
    """Register users and manage their authenticated sessions."""

    def __init__(
        self,
        store: Optional[AuthStore] = None,
        *,
        clock: Callable[[], float] = time.time,
        jwt_secret: str | bytes | None = None,
    ) -> None:
        self._store = store if store is not None else AuthStore.from_environment()
        self._clock = clock
        configured_secret = jwt_secret if jwt_secret is not None else os.environ.get("JWT_SECRET")
        if configured_secret is None:
            self._jwt_secret = _PROCESS_JWT_SECRET
        elif isinstance(configured_secret, str):
            self._jwt_secret = configured_secret.encode("utf-8")
        else:
            self._jwt_secret = configured_secret
        if len(self._jwt_secret) < _JWT_SECRET_MIN_BYTES:
            raise ValueError("JWT_SECRET must contain at least 32 bytes")

    def register_user(self, username: str, password: str) -> dict[str, str]:
        normalized_username = _validate_username(username)
        password_hash = _hash_password(password)
        try:
            user = self._store.create_user(normalized_username, password_hash)
        except UsernameAlreadyExists:
            raise ValueError("Username is unavailable") from None
        return self._identity(user)

    def authenticate_user(self, username: str, password: str) -> Optional[dict[str, str]]:
        try:
            normalized_username = _validate_username(username)
            _password_bytes(password)
        except ValueError:
            return None
        user = self._store.get_user_by_username(normalized_username)
        stored_hash = user["password_hash"] if user is not None else _DUMMY_PASSWORD_HASH
        if not _verify_password(password, stored_hash) or user is None:
            return None
        return self._identity(user)

    def create_session(self, user_id: str, ttl_seconds: int = 86400) -> str:
        if not isinstance(user_id, str) or not user_id or len(user_id) > 64:
            raise ValueError("Invalid user identifier")
        if (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, int)
            or not 1 <= ttl_seconds <= _MAX_SESSION_TTL
        ):
            raise ValueError("Session lifetime is outside the allowed range")
        user = self._store.get_user_by_id(user_id)
        if user is None:
            raise ValueError("Unknown user")
        issued_at = int(self._clock())
        expires_at = issued_at + ttl_seconds
        header = {"alg": "HS256", "typ": "JWT"}
        payload = {
            "iss": _JWT_ISSUER,
            "sub": user_id,
            "iat": issued_at,
            "exp": expires_at,
            "jti": secrets.token_urlsafe(18),
        }
        signing_input = ".".join(
            (
                _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
                _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")),
            )
        )
        signature = hmac.new(
            self._jwt_secret, signing_input.encode("ascii"), hashlib.sha256
        ).digest()
        token = f"{signing_input}.{_b64url_encode(signature)}"
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        self._store.create_session(token_hash, user_id, expires_at)
        return token

    def get_session(self, raw_token: str) -> Optional[dict[str, str]]:
        if not isinstance(raw_token, str) or not 1 <= len(raw_token) <= 2048:
            return None
        try:
            header_text, payload_text, signature_text = raw_token.split(".")
            signing_input = f"{header_text}.{payload_text}"
            header = json.loads(_b64url_decode(header_text))
            payload = json.loads(_b64url_decode(payload_text))
            signature = _b64url_decode(signature_text)
            expected_signature = hmac.new(
                self._jwt_secret, signing_input.encode("ascii"), hashlib.sha256
            ).digest()
            if (
                not isinstance(header, dict)
                or header != {"alg": "HS256", "typ": "JWT"}
                or not isinstance(payload, dict)
                or payload.get("iss") != _JWT_ISSUER
                or not isinstance(payload.get("sub"), str)
                or not isinstance(payload.get("jti"), str)
                or isinstance(payload.get("exp"), bool)
                or not isinstance(payload.get("exp"), int)
                or not hmac.compare_digest(signature, expected_signature)
            ):
                return None
            if payload["exp"] <= int(self._clock()):
                token_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
                self._store.delete_session(token_hash)
                return None
            token_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
        except (UnicodeEncodeError, ValueError, TypeError, json.JSONDecodeError):
            return None
        session = self._store.get_session(token_hash)
        if (
            session is None
            or session["user_id"] != payload["sub"]
            or int(session["expires_at"]) != payload["exp"]
        ):
            return None
        if int(session["expires_at"]) <= int(self._clock()):
            self._store.delete_session(token_hash)
            return None
        user = self._store.get_user_by_id(session["user_id"])
        return self._identity(user) if user is not None else None

    def revoke_session(self, raw_token: str) -> bool:
        if not isinstance(raw_token, str) or not 1 <= len(raw_token) <= 2048:
            return False
        try:
            token_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
        except UnicodeEncodeError:
            return False
        return self._store.delete_session(token_hash)

    def change_password(
        self, user_id: str, current_password: str, new_password: str
    ) -> None:
        user = self._store.get_user_by_id(user_id)
        if user is None or not _verify_password(current_password, user["password_hash"]):
            raise ValueError("Current password is incorrect")
        password_hash = _hash_password(new_password)
        if not self._store.update_password_hash(user_id, password_hash):
            raise RuntimeError("Could not update the account password")
        self._store.delete_sessions_for_user(user_id)

    def create_record(
        self,
        user_id: str,
        kind: str,
        title: str,
        created_at: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self._store.create_record(user_id, kind, title, created_at, payload)

    def list_records(
        self, user_id: str, kind: str | None = None
    ) -> list[dict[str, Any]]:
        return self._store.list_records(user_id, kind)

    def delete_record(self, user_id: str, record_id: str) -> bool:
        return self._store.delete_record(user_id, record_id)

    @staticmethod
    def _identity(user: Optional[dict[str, Any]]) -> dict[str, str]:
        if user is None:
            raise ValueError("Unknown user")
        return {"id": str(user["id"]), "username": str(user["username"])}
