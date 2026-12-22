"""
Sign-in. Individual accounts are on by default:

- First start: with no accounts yet, the app shows a set-up page to create the administrator
  (email and password). It asks for a one-time setup code printed in the server's console or log
  (the terminal running `streamlit run`, or `docker logs`), so that whoever reaches a hosted copy
  first cannot claim it.
- Or configure the administrator in the environment or Streamlit secrets: ADMIN_PASSWORD with ADMIN_USERNAME and/or ADMIN_EMAIL creates the administrator on
  first start; the administrator adds other users in Settings. Users sign in with a username and
  password on the "Sign in" tab. Administrators sign in separately, on the "Administrator" tab,
  with their email address (ADMIN_EMAIL) or username; the user tab does not accept them.
  Administrator sign-ins last 7 days instead of 30.
- Shared password: APP_PASSWORD alone (without ADMIN_PASSWORD) asks everyone for one password.
- AGROCLIMATIC_NO_LOGIN=1 turns sign-in off (a computer only you use).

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
import secrets
import time

import streamlit as st

COOKIE = "agroclimatic_auth"
DAYS = 30
ADMIN_DAYS = 7  # shorter for the account that can manage users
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


def login_disabled() -> bool:
    return (setting("AGROCLIMATIC_NO_LOGIN") or "").strip().lower() in ("1", "true", "yes")


def accounts_enabled() -> bool:
    """Individual sign-in: on unless turned off, or replaced by a shared APP_PASSWORD."""
    if login_disabled():
        return False
    return not (_password() and not setting("ADMIN_PASSWORD"))


def admin_configured() -> bool:
    """The administrator is defined in the environment or secrets (otherwise: first-start set-up)."""
    return bool(setting("ADMIN_PASSWORD") and (setting("ADMIN_USERNAME") or setting("ADMIN_EMAIL")))


def admin_username() -> str:
    return setting("ADMIN_USERNAME") or "admin"


def session_days(user: dict | None) -> int:
    return ADMIN_DAYS if user and user.get("role") == "admin" else DAYS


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
    """Key for signing sign-in cookies: AUTH_SECRET, ADMIN_PASSWORD, or a random key kept in the database."""
    configured = setting("AUTH_SECRET") or setting("ADMIN_PASSWORD")
    if configured:
        return configured
    from agroclimatic.data.store import KEEP_META
    from agroclimatic.ui.common import accounts_store

    store = accounts_store()
    key = store.get_meta(KEEP_META)
    if not key:
        key = secrets.token_hex(32)
        store.set_meta(KEEP_META, key)
    return key


@st.cache_resource(show_spinner=False)
def setup_code() -> str:
    """One-time code for creating the first administrator, shown only in the server console/log."""
    code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
    print(
        f"\n  AgroClimatic first-start setup code: {code}\n"
        "  Enter it on the set-up page to create the administrator account.\n",
        flush=True,
    )
    return code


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
    from agroclimatic.data.accounts import AccountError, ensure_admin
    from agroclimatic.ui.common import accounts_store

    store = accounts_store()
    if admin_configured():
        try:
            ensure_admin(store, admin_username(), setting("ADMIN_PASSWORD"), setting("ADMIN_EMAIL"))
        except AccountError as e:
            st.error(f"ADMIN_USERNAME / ADMIN_EMAIL / ADMIN_PASSWORD: {e}")
            st.stop()
    elif not store.list_users():
        _setup_form(store)
        st.stop()
    if current_user():
        token = st.session_state.pop("_set_cookie", None)
        if token:
            _write_cookie(token, session_days(current_user()) * 86_400)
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
    st.title("AgroClimatic")
    user_tab, admin_tab = st.tabs(["Sign in", "Administrator"])
    with user_tab:
        _user_form(store)
    with admin_tab:
        _admin_form(store)
    st.stop()


def _setup_form(store) -> None:
    from agroclimatic.data.accounts import AccountError, create_user
    from agroclimatic.data.store import DEFAULT_WORKSPACE

    code = setup_code()
    st.title("Set up AgroClimatic")
    st.write(
        "Create the administrator account. The administrator signs in on the Administrator tab with this "
        "email address, adds other users in Settings, and owns the existing records."
    )
    with st.form("setup"):
        email = st.text_input("Email", autocomplete="email")
        c = st.columns(2)
        pw = c[0].text_input("Password", type="password", autocomplete="new-password", help="At least 8 characters")
        pw2 = c[1].text_input("Repeat password", type="password", autocomplete="new-password")
        entered = st.text_input(
            "Setup code",
            placeholder="XXXX-XXXX-XXXX",
            help="Printed in the window where the app is running (Docker: `docker logs agroclimatic`).",
        )
        ok = st.form_submit_button("Create administrator", type="primary")
    st.info(
        "**Where to find the setup code.** It was just printed in the window where the app is running, on the "
        "line *AgroClimatic first-start setup code*. With Docker, run `docker logs agroclimatic` (or the name you "
        "gave the container). It is not shown on this page, so only the person running the app can create the "
        "administrator. A new code is printed each time the app restarts."
    )
    if not ok:
        return
    if locked_out("setup"):
        st.error("Too many wrong setup codes. Try again in 15 minutes.")
        return
    if not hmac.compare_digest(entered.strip().upper().encode(), code.encode()):
        record_failure("setup")
        st.error("The setup code is not correct. Copy it from the console or log where the app is running.")
        return
    if not email.strip():
        st.error("Enter your email address: it is how the administrator signs in.")
        return
    if pw != pw2:
        st.error("The passwords do not match.")
        return
    try:
        user = create_user(store, "admin", pw, "admin", DEFAULT_WORKSPACE, email=email)
    except AccountError as e:
        st.error(str(e))
        return
    _signed_in(user)


def _signed_in(user: dict) -> None:
    token = make_user_token(_secret(), user, days=session_days(user))
    st.session_state.update(_user=user, _signed_out=False, _set_cookie=token)
    st.rerun()


def _user_form(store) -> None:
    from agroclimatic.data.accounts import authenticate

    with st.form("login"):
        username = st.text_input("Username", autocomplete="username")
        entered = st.text_input("Password", type="password", autocomplete="current-password")
        ok = st.form_submit_button("Sign in", type="primary")
    if ok:
        name = username.strip().lower()
        if locked_out(name):
            st.error("Too many wrong passwords for this username. Try again in 15 minutes.")
            return
        user = authenticate(store, name, entered)
        if user and user["role"] == "admin":
            st.error("Administrator accounts sign in on the Administrator tab.")
            return
        if user:
            _failures.pop(name, None)
            _signed_in(user)
        record_failure(name)
        st.error("Incorrect username or password.")
    st.caption("Forgotten your password? Ask the administrator to set a new one.")


def _admin_form(store) -> None:
    from agroclimatic.data.accounts import authenticate_admin

    with st.form("login-admin"):
        login = st.text_input(
            "Email",
            autocomplete="email",
            help="The administrator's email address (ADMIN_EMAIL). An administrator without one uses their username.",
        )
        entered = st.text_input("Password", type="password", autocomplete="current-password", key="admin-pw")
        ok = st.form_submit_button("Sign in as administrator", type="primary")
    if ok:
        key = "admin:" + login.strip().lower()  # separate lockout from the user tab
        if locked_out(key):
            st.error("Too many wrong passwords. Try again in 15 minutes.")
            return
        user = authenticate_admin(store, login, entered)
        if user:
            _failures.pop(key, None)
            _signed_in(user)
        record_failure(key)
        st.error("Incorrect email or password, or not an administrator account.")
    st.caption(f"Administrator sign-ins last {ADMIN_DAYS} days. Use the Sign in tab for other accounts.")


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
    st.title("AgroClimatic")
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
