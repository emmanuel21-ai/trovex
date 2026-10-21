
"""
Trovex user store with password hashing and login tokens.
For local development and testing.
"""
import json
import os
import hashlib
import secrets
import threading

USERS_FILE = "users.json"
TOKEN_FILE = "tokens.json"
_lock = threading.RLock()


def _load_file(path):
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_file(path, data):
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(temp_path, path)


def _load():
    try:
        return _load_file(USERS_FILE)
    except (OSError, ValueError):
        return {}


def _save(users):
    _save_file(USERS_FILE, users)


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt.encode(),
        100_000
    ).hex()


def create_user(name: str, email: str, phone: str, password: str):
    with _lock:
        users = _load()
        key = email.strip().lower()
        phone = phone.strip()

        if key in users:
            raise ValueError("An account with this email already exists")

        for user in users.values():
            if user["phone"] == phone:
                raise ValueError("An account with this phone number already exists")

        salt = secrets.token_hex(16)
        users[key] = {
            "name": name.strip(),
            "email": email.strip(),
            "phone": phone,
            "salt": salt,
            "password_hash": _hash_password(password, salt),
        }
        _save(users)

        return {
            "name": users[key]["name"],
            "email": users[key]["email"],
            "phone": users[key]["phone"],
        }


def verify_user(identifier: str, password: str):
    with _lock:
        users = _load()
        identifier = identifier.strip().lower()

        user = users.get(identifier)

        if not user:
            for candidate in users.values():
                if candidate["phone"].strip().lower() == identifier:
                    user = candidate
                    break

        if not user:
            return None

        attempt_hash = _hash_password(password, user["salt"])

        if not secrets.compare_digest(attempt_hash, user["password_hash"]):
            return None

        return {
            "name": user["name"],
            "email": user["email"],
            "phone": user["phone"],
        }


def create_token(user):
    """Create and save a random token associated with a user."""
    token = secrets.token_urlsafe(32)

    with _lock:
        tokens = _load_file(TOKEN_FILE)
        tokens[token] = user["email"].strip().lower()
        _save_file(TOKEN_FILE, tokens)

    return token


def get_user_by_token(token: str):
    """Return the user associated with a valid token, or None."""
    if not token:
        return None

    with _lock:
        try:
            tokens = _load_file(TOKEN_FILE)
            email = tokens.get(token)
            if not email:
                return None

            users = _load()
            user = users.get(email)

            if not user:
                return None

            return {
                "name": user["name"],
                "email": user["email"],
                "phone": user["phone"],
            }
        except (OSError, ValueError):
            return None


def revoke_token(token: str):
    """Invalidate a token, for example when a user logs out."""
    with _lock:
        try:
            tokens = _load_file(TOKEN_FILE)
        except (OSError, ValueError):
            return

        if token in tokens:
            del tokens[token]
            _save_file(TOKEN_FILE, tokens)
