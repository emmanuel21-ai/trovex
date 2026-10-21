
"""
Trovex user store with password hashing and persistent login tokens.
Uses PostgreSQL when DATABASE_URL is configured.
Falls back to JSON files for local development.
"""

import json
import os
import hashlib
import secrets
import threading

USERS_FILE = "users.json"
TOKEN_FILE = "tokens.json"
_lock = threading.RLock()


def _database_url():
    return os.getenv("DATABASE_URL", "").strip()


def _connect():
    import psycopg
    return psycopg.connect(_database_url())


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
        100_000,
    ).hex()


def _ensure_tables(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS trovex_users (
            email TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL UNIQUE,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS trovex_tokens (
            token TEXT PRIMARY KEY,
            email TEXT NOT NULL
        )
    """)

    # Preserve legacy JSON accounts and tokens if those files exist.
    try:
        old_users = _load_file(USERS_FILE)
    except (OSError, ValueError):
        old_users = {}

    for key, user in old_users.items():
        conn.execute(
            """
            INSERT INTO trovex_users
                (email, name, phone, salt, password_hash)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            (
                key.strip().lower(),
                user["name"],
                user["phone"].strip(),
                user["salt"],
                user["password_hash"],
            ),
        )

    try:
        old_tokens = _load_file(TOKEN_FILE)
    except (OSError, ValueError):
        old_tokens = {}

    for token, email in old_tokens.items():
        conn.execute(
            """
            INSERT INTO trovex_tokens (token, email)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
            """,
            (token, email.strip().lower()),
        )


def _public_user(user):
    if not user:
        return None
    return {
        "name": user["name"],
        "email": user["email"],
        "phone": user["phone"],
    }


def create_user(name: str, email: str, phone: str, password: str):
    name = name.strip()
    email = email.strip().lower()
    phone = phone.strip()

    salt = secrets.token_hex(16)
    password_hash = _hash_password(password, salt)

    with _lock:
        if _database_url():
            try:
                with _connect() as conn:
                    _ensure_tables(conn)

                    existing = conn.execute(
                        """
                        SELECT email FROM trovex_users
                        WHERE email = %s OR phone = %s
                        """,
                        (email, phone),
                    ).fetchone()

                    if existing:
                        if existing[0] == email:
                            raise ValueError(
                                "An account with this email already exists"
                            )
                        raise ValueError(
                            "An account with this phone number already exists"
                        )

                    conn.execute(
                        """
                        INSERT INTO trovex_users
                            (email, name, phone, salt, password_hash)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (email, name, phone, salt, password_hash),
                    )
            except ValueError:
                raise
            except Exception as exc:
                if getattr(exc, "sqlstate", None) == "23505":
                    raise ValueError(
                        "An account with this email or phone number already exists"
                    ) from exc
                raise

            return {"name": name, "email": email, "phone": phone}

        users = _load()

        if email in users:
            raise ValueError("An account with this email already exists")

        for user in users.values():
            if user["phone"] == phone:
                raise ValueError(
                    "An account with this phone number already exists"
                )

        users[email] = {
            "name": name,
            "email": email,
            "phone": phone,
            "salt": salt,
            "password_hash": password_hash,
        }
        _save(users)

        return {"name": name, "email": email, "phone": phone}


def verify_user(identifier: str, password: str):
    identifier = identifier.strip().lower()

    with _lock:
        if _database_url():
            with _connect() as conn:
                _ensure_tables(conn)

                user = conn.execute(
                    """
                    SELECT name, email, phone, salt, password_hash
                    FROM trovex_users
                    WHERE LOWER(email) = %s OR LOWER(phone) = %s
                    LIMIT 1
                    """,
                    (identifier, identifier),
                ).fetchone()

                if not user:
                    return None

                name, email, phone, salt, stored_hash = user
                attempt_hash = _hash_password(password, salt)

                if not secrets.compare_digest(attempt_hash, stored_hash):
                    return None

                return {
                    "name": name,
                    "email": email,
                    "phone": phone,
                }

        users = _load()
        user = users.get(identifier)

        if not user:
            for candidate in users.values():
                if candidate["phone"].strip().lower() == identifier:
                    user = candidate
                    break

        if not user:
            return None

        attempt_hash = _hash_password(password, user["salt"])

        if not secrets.compare_digest(
            attempt_hash, user["password_hash"]
        ):
            return None

        return _public_user(user)


def create_token(user):
    """Create and save a random token associated with a user."""
    token = secrets.token_urlsafe(32)
    email = user["email"].strip().lower()

    with _lock:
        if _database_url():
            with _connect() as conn:
                _ensure_tables(conn)
                conn.execute(
                    """
                    INSERT INTO trovex_tokens (token, email)
                    VALUES (%s, %s)
                    """,
                    (token, email),
                )
        else:
            tokens = _load_file(TOKEN_FILE)
            tokens[token] = email
            _save_file(TOKEN_FILE, tokens)

    return token


def get_user_by_token(token: str):
    """Return the user associated with a valid token, or None."""
    if not token:
        return None

    with _lock:
        if _database_url():
            with _connect() as conn:
                _ensure_tables(conn)
                user = conn.execute(
                    """
                    SELECT u.name, u.email, u.phone
                    FROM trovex_tokens AS t
                    JOIN trovex_users AS u ON u.email = t.email
                    WHERE t.token = %s
                    """,
                    (token,),
                ).fetchone()

                if not user:
                    return None

                return {
                    "name": user[0],
                    "email": user[1],
                    "phone": user[2],
                }

        try:
            tokens = _load_file(TOKEN_FILE)
            email = tokens.get(token)

            if not email:
                return None

            users = _load()
            user = users.get(email)

            return _public_user(user)
        except (OSError, ValueError):
            return None


def revoke_token(token: str):
    """Invalidate a token when a user logs out."""
    with _lock:
        if _database_url():
            with _connect() as conn:
                _ensure_tables(conn)
                conn.execute(
                    "DELETE FROM trovex_tokens WHERE token = %s",
                    (token,),
                )
            return

        try:
            tokens = _load_file(TOKEN_FILE)
        except (OSError, ValueError):
            return

        if token in tokens:
            del tokens[token]
            _save_file(TOKEN_FILE, tokens)
