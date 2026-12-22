"""
User accounts.

Passwords are stored only as scrypt hashes (RFC 7914; N = 2¹⁴, r = 8, p = 1, 16-byte random salt),
the memory-hard function recommended by OWASP for password storage when Argon2 is unavailable.
Each user works in a workspace: the administrator's is "default" (the data that existed before
accounts were turned on); other users get their own, or share the administrator's.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from .store import DEFAULT_WORKSPACE, WORKSPACE_RE, utc_now

ROLES = ("admin", "user")
MIN_PASSWORD = 8
_N, _R, _P = 2**14, 8, 1
# Deliberately simple: one @, no spaces, a dot in the domain. Full RFC 5322 parsing is not needed to
# match an address the operator typed into ADMIN_EMAIL.
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AccountError(ValueError):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(digest) // 2
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


_DUMMY = hash_password(secrets.token_hex(8))  # equalises timing for unknown usernames


def check_username(username: str) -> str:
    name = username.strip().lower()
    if not WORKSPACE_RE.match(name):
        raise AccountError("Usernames use 1–40 lowercase letters, digits, - or _, starting with a letter or digit.")
    return name


def check_email(email: str) -> str:
    address = email.strip().lower()
    if not EMAIL_RE.match(address):
        raise AccountError("Enter an email address such as name@example.org.")
    return address


def check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"Passwords need at least {MIN_PASSWORD} characters.")


def create_user(
    store, username: str, password: str, role: str = "user", workspace: str | None = None, email: str | None = None
) -> dict:
    name = check_username(username)
    address = check_email(email) if email else None
    check_password(password)
    if role not in ROLES:
        raise AccountError(f"Unknown role: {role}")
    if store.get_user(name):
        raise AccountError(f"The username “{name}” is taken.")
    if address and any(u.get("email") == address for u in store.list_users()):
        raise AccountError(f"The email address {address} is already used by another account.")
    user = {
        "username": name,
        "hash": hash_password(password),
        "role": role,
        "workspace": workspace or name,
        "createdAt": utc_now(),
    }
    if address:
        user["email"] = address
    store.put_user(user)
    return user


def set_password(store, username: str, password: str) -> dict:
    user = store.get_user(username)
    if not user:
        raise AccountError("No such user.")
    check_password(password)
    user = {**user, "hash": hash_password(password)}
    store.put_user(user)
    return user


def delete_user(store, username: str, acting: str) -> None:
    if username == acting:
        raise AccountError("You cannot delete your own account.")
    user = store.get_user(username)
    if user and user["role"] == "admin" and sum(u["role"] == "admin" for u in store.list_users()) <= 1:
        raise AccountError("Keep at least one administrator.")
    store.delete_user(username)


def authenticate(store, username: str, password: str) -> dict | None:
    user = store.get_user(username.strip().lower())
    ok = verify_password(password, user["hash"] if user else _DUMMY)
    return user if user and ok else None


def authenticate_admin(store, login: str, password: str) -> dict | None:
    """
    Administrator sign-in: `login` is the administrator's email address (ADMIN_EMAIL) or, for an
    administrator without one, their username. Accounts that are not administrators never match.
    """
    key = login.strip().lower()
    users = store.list_users()
    user = next((u for u in users if u["role"] == "admin" and u.get("email") == key), None) or next(
        (u for u in users if u["role"] == "admin" and u["username"] == key), None
    )
    ok = verify_password(password, user["hash"] if user else _DUMMY)
    return user if user and ok else None


def ensure_admin(store, username: str, password: str, email: str | None = None) -> None:
    """
    Create the configured administrator (workspace "default") if that account does not exist yet,
    and keep its email address in step with ADMIN_EMAIL (the address is not otherwise editable).
    """
    name = check_username(username)
    address = check_email(email) if email else None
    user = store.get_user(name)
    if user is None:
        user = create_user(store, name, password, "admin", DEFAULT_WORKSPACE)
    if address and user.get("email") != address:
        for other in store.list_users():  # an address belongs to one account only
            if other["username"] != name and other.get("email") == address:
                store.put_user({k: v for k, v in other.items() if k != "email"})
        store.put_user({**user, "email": address})
