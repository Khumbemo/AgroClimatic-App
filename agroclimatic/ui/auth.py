"""
Sign-in for hosted deployments, configured in the environment or Streamlit secrets:

- Accounts: ADMIN_USERNAME and ADMIN_PASSWORD create the administrator on first start; the
  administrator adds other users in Settings. Each user signs in with a username and password.
- Shared password: APP_PASSWORD alone asks everyone for the same password.
- Neither: no sign-in (for a computer only you use).

After signing in, the browser keeps a signed cookie for 30 days, so reloading a page or opening a
link does not ask again. The cookie holds only the username, an expiry time and an HMAC-SHA256
signature; it cannot be forged without the server secret, and changing a password (or
APP_PASSWORD) signs that user (or everyone) out.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time

import streamlit as st

COOKIE = "agroclimatic_auth"
DAYS = 30
MAX_FAILURES, LOCK_SECONDS = 10, 15 * 60
_failures: dict[str, list[float]] = {}  # username → times of recent wrong passwords (this server)


def locked_out(username: str, now: float | None = None) -> bool:
    now = now if now is not None else time.time()
    recent = [t for t in _failures.get(username, []) if now - t < LOCK_SECONDS]
    _failures[username] = recent
    return len(recent) >= MAX_FAILURES


def record_failure(username: str, now: float | None = None) -> None:
    _failures.setdefault(username, []).append(now if now is not None else time.time())


def setting(name: str) -> str | None:
    """A value from the environment or Streamlit secrets."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        return st.secrets.get(name) or None
    except Exception:
        return None


def _password() -> str | None:
    return setting("APP_PASSWORD")


def password_enabled() -> bool:
    return bool(_password()) or accounts_enabled()


def accounts_enabled() -> bool:
    return bool(setting("ADMIN_USERNAME") and setting("ADMIN_PASSWORD"))


def current_user() -> dict | None:
    """The signed-in account (accounts mode only)."""
    return st.session_state.get("_user")


def current_workspace() -> str:
    user = current_user()
    return user["workspace"] if user else "default"


def _signature(password: str, expires: int) -> str:
    return hmac.new(password.encode(), f"agroclimatic-sign-in:{expires}".encode(), hashlib.sha256).hexdigest()


def make_token(password: str, now: float | None = None, days: int = DAYS) -> str:
    """Sign-in token "expiry.signature" valid for `days`."""
    expires = int((now if now is not None else time.time()) + days * 86_400)
    return f"{expires}.{_signature(password, expires)}"


def token_valid(password: str, token: str | None, now: float | None = None) -> bool:
    """True for an unexpired token signed with this password."""
    try:
        expires_text, sig = (token or "").split(".", 1)
        expires = int(expires_text)
    except ValueError:
        return False
    if expires < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(sig, _signature(password, expires))


def _user_signature(secret: str, username: str, pw_hash: str, expires: int) -> str:
    msg = f"agroclimatic-user:{username}:{expires}:{pw_hash}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def make_user_token(secret: str, user: dict, now: float | None = None, days: int = DAYS) -> str:
    """Sign-in token "username.expiry.signature"; usernames contain no dots."""
    expires = int((now if now is not None else time.time()) + days * 86_400)
    return f"{user['username']}.{expires}.{_user_signature(secret, user['username'], user['hash'], expires)}"


def user_from_token(secret: str, token: str | None, lookup, now: float | None = None) -> dict | None:
    """The account a valid, unexpired token belongs to; `lookup(username)` reads the account."""
    try:
        username, expires_text, sig = (token or "").split(".", 2)
        expires = int(expires_text)
    except ValueError:
        return None
    if expires < (now if now is not None else time.time()):
        return None
    user = lookup(username)
    if not user:
        return None
    ok = hmac.compare_digest(sig, _user_signature(secret, username, user["hash"], expires))
    return user if ok else None


def _secret() -> str:
    return setting("AUTH_SECRET") or setting("ADMIN_PASSWORD") or ""


def _write_cookie(value: str, max_age: int) -> None:
    # Runs in the page: SameSite=Strict, Secure on HTTPS; max_age 0 deletes the cookie.
    st.html(
        f"""<script>
document.cookie = {json.dumps(COOKIE)} + "=" + {json.dumps(value)} + "; Max-Age={max_age}; Path=/; SameSite=Strict"
  + (location.protocol === "https:" ? "; Secure" : "");
</script>""",
        unsafe_allow_javascript=True,
    )


def _require_account() -> None:
    from agroclimatic.data.accounts import AccountError, authenticate, ensure_admin
    from agroclimatic.ui.common import accounts_store

    store = accounts_store()
    try:
        ensure_admin(store, setting("ADMIN_USERNAME"), setting("ADMIN_PASSWORD"))
    except AccountError as e:
        st.error(f"ADMIN_USERNAME / ADMIN_PASSWORD: {e}")
        st.stop()
    if current_user():
        token = st.session_state.pop("_set_cookie", None)
        if token:
            _write_cookie(token, DAYS * 86_400)
        fresh = store.get_user(current_user()["username"])  # role or workspace may have changed
        if fresh and fresh["hash"] == current_user()["hash"]:
            st.session_state["_user"] = fresh
            return
        st.session_state.pop("_user", None)  # deleted, or password changed elsewhere
    signed_out = st.session_state.get("_signed_out", False)
    if not signed_out:
        user = user_from_token(_secret(), st.context.cookies.get(COOKIE), store.get_user)
        if user:
            st.session_state["_user"] = user
            return
    else:
        _write_cookie("", 0)
    st.title(":material/potted_plant: AgroClimatic")
    with st.form("login"):
        username = st.text_input("Username", autocomplete="username")
        entered = st.text_input("Password", type="password", autocomplete="current-password")
        ok = st.form_submit_button("Sign in", type="primary")
    if ok:
        name = username.strip().lower()
        if locked_out(name):
            st.error("Too many wrong passwords for this username. Try again in 15 minutes.")
            st.stop()
        user = authenticate(store, name, entered)
        if user:
            _failures.pop(name, None)
            st.session_state.update(_user=user, _signed_out=False, _set_cookie=make_user_token(_secret(), user))
            st.rerun()
        record_failure(name)
        st.error("Incorrect username or password.")
    st.caption("Forgotten your password? Ask the administrator to set a new one.")
    st.stop()


def require_password() -> None:
    if accounts_enabled():
        _require_account()
        return
    expected = _password()
    if not expected:
        return
    if st.session_state.get("_authenticated"):
        token = st.session_state.pop("_set_cookie", None)
        if token:  # just signed in: remember it in this browser
            _write_cookie(token, DAYS * 86_400)
        return
    signed_out = st.session_state.get("_signed_out", False)
    if not signed_out and token_valid(expected, st.context.cookies.get(COOKIE)):
        st.session_state["_authenticated"] = True
        return
    if signed_out:
        _write_cookie("", 0)
    st.title(":material/potted_plant: AgroClimatic")
    with st.form("login"):
        entered = st.text_input("Password", type="password")
        ok = st.form_submit_button("Sign in", type="primary")
    if ok:
        if hmac.compare_digest(entered.encode(), expected.encode()):
            st.session_state.update(_authenticated=True, _signed_out=False, _set_cookie=make_token(expected))
            st.rerun()
        st.error("Incorrect password.")
    st.stop()


def sign_out() -> None:
    """Forget the sign-in in this session and browser."""
    st.session_state.update(_authenticated=False, _signed_out=True)
    st.session_state.pop("_user", None)
    st.rerun()
