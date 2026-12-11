"""Accounts: password hashing, account rules, sign-in tokens and per-user data in the app."""

import os
from pathlib import Path

import pytest

from agroclimatic.data import accounts as acc
from agroclimatic.data.store import Store
from agroclimatic.ui.auth import make_user_token, user_from_token

ROOT = Path(__file__).resolve().parents[1]


def test_password_hashes_are_salted_and_verify():
    h1, h2 = acc.hash_password("correct horse"), acc.hash_password("correct horse")
    assert h1 != h2 and h1.startswith("scrypt$16384$8$1$")
    assert acc.verify_password("correct horse", h1) and not acc.verify_password("wrong horse", h1)
    assert not acc.verify_password("x", "garbage")


def test_account_rules():
    s = Store(":memory:")
    acc.ensure_admin(s, "Admin", "adminpass1")
    acc.ensure_admin(s, "admin", "different")  # already exists: unchanged
    admin = s.get_user("admin")
    assert admin["role"] == "admin" and admin["workspace"] == "default"
    assert acc.authenticate(s, "ADMIN ", "adminpass1") and not acc.authenticate(s, "admin", "different")
    assert acc.authenticate(s, "nobody", "adminpass1") is None
    u = acc.create_user(s, "asha", "longenough")
    assert u["workspace"] == "asha" and u["role"] == "user"
    for bad in [("asha", "longenough"), ("bad name", "longenough"), ("../x", "longenough"), ("ok", "short")]:
        with pytest.raises(acc.AccountError):
            acc.create_user(s, *bad)
    with pytest.raises(acc.AccountError, match="own account"):
        acc.delete_user(s, "admin", "admin")
    with pytest.raises(acc.AccountError, match="one administrator"):
        acc.delete_user(s, "admin", "asha")
    acc.delete_user(s, "asha", "admin")
    assert s.get_user("asha") is None


def test_sign_in_tokens_expire_and_end_with_a_password_change():
    s = Store(":memory:")
    user = acc.create_user(s, "ravi", "password1")
    token = make_user_token("server-secret", user, now=1000)
    assert user_from_token("server-secret", token, s.get_user, now=2000)["username"] == "ravi"
    assert user_from_token("other-secret", token, s.get_user, now=2000) is None
    assert user_from_token("server-secret", token, s.get_user, now=1000 + 31 * 86400) is None
    forged = token.replace("ravi", "admin", 1)
    assert user_from_token("server-secret", forged, s.get_user, now=2000) is None
    acc.set_password(s, "ravi", "password2")
    assert user_from_token("server-secret", token, s.get_user, now=2000) is None


def test_repeated_wrong_passwords_lock_the_username_for_a_while():
    from agroclimatic.ui import auth

    for i in range(auth.MAX_FAILURES):
        assert not auth.locked_out("mallory", now=1000 + i)
        auth.record_failure("mallory", now=1000 + i)
    assert auth.locked_out("mallory", now=1100)
    assert not auth.locked_out("mallory", now=1000 + auth.LOCK_SECONDS + 20)


@pytest.fixture
def accounts_app(tmp_path, monkeypatch):
    import agroclimatic.data.store as store_mod
    import agroclimatic.ui.common as common

    db = tmp_path / "acc.db"
    monkeypatch.setattr(store_mod, "DEFAULT_PATH", db)
    monkeypatch.setattr(common, "DEFAULT_PATH", db)
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin-pass-1")
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    return db


def sign_in(username, password):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    assert at.text_input[0].label == "Username"
    at.text_input[0].set_value(username)
    at.text_input[1].set_value(password)
    at.button[0].click().run()
    return at


def test_users_sign_in_and_see_only_their_workspace(accounts_app):
    at = sign_in("admin", "wrong-password")
    assert any("Incorrect username or password" in e.value for e in at.error)
    at = sign_in("admin", "admin-pass-1")
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["_user"]["role"] == "admin"

    at.switch_page("app_pages/settings.py").run()
    assert any(h.value == "Users" for h in at.subheader)
    form_inputs = [w for w in at.text_input if w.label in ("Username", "Temporary password")]
    form_inputs[0].set_value("Asha")
    form_inputs[1].set_value("asha-pass-1")
    next(r for r in at.radio if r.label == "Data").set_value("own")
    next(b for b in at.button if b.label == "Add user").click().run()
    assert not at.exception, [e.value for e in at.exception]
    users = {u["username"]: u for u in Store(accounts_app).list_users()}
    assert users["asha"]["workspace"] == "asha"

    # Admin adds a species to the default workspace; Asha's separate workspace does not see it.
    Store(accounts_app).add("species", {"botanicalName": "Admin only species"})
    asha = sign_in("asha", "asha-pass-1")
    assert not asha.exception, [e.value for e in asha.exception]
    asha.switch_page("app_pages/species.py").run()
    text = " ".join(str(d.value.to_dict()) for d in asha.dataframe)
    assert "Admin only species" not in text
    assert Path(str(accounts_app).replace("acc.db", "acc-asha.db")).exists()
    asha.switch_page("app_pages/settings.py").run()
    assert not any(h.value == "Users" for h in asha.subheader)  # not an administrator
    assert os.environ["ADMIN_USERNAME"] == "admin"
