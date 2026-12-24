import json
from datetime import date

import streamlit as st

from agroclimatic import __version__
from agroclimatic.data.accounts import AccountError, create_user, delete_user, set_password, verify_password
from agroclimatic.data.backup import export_backup, restore_backup
from agroclimatic.data.fields import COLLECTION_LABELS
from agroclimatic.data.schema import COLLECTIONS
from agroclimatic.data.seed import load_examples, remove_examples, split_examples
from agroclimatic.data.store import DEFAULT_WORKSPACE
from agroclimatic.services.ai import ai_enabled, model
from agroclimatic.ui import theme
from agroclimatic.ui.auth import accounts_enabled, current_user, password_enabled, sign_out
from agroclimatic.ui.common import accounts_store, flash, header, row, store


def example_name(collection: str, record: dict) -> str:
    name = next((record[k] for k in ("batchNumber", "lotNumber", "name", "date") if record.get(k)), record["id"])
    return f"{COLLECTION_LABELS.get(collection, collection)}: {name}"


s = store()
header("Settings")

appearance_tab, data_tab, account_tab, about_tab = st.tabs(["Appearance", "Data", "Account", "About"])

with appearance_tab:
    current, background, mode_ = theme.preferences()
    if theme.available():
        names, modes = list(theme.THEMES), list(theme.MODES)
        c = row(2, "bottom")
        picked = c[0].selectbox(
            "Colour theme",
            names,
            index=names.index(current),
            format_func=lambda n: f"{n} · {theme.THEMES[n].about}",
            key="theme-pick",
        )
        picked_mode = c[1].radio(
            "Light or dark",
            modes,
            index=modes.index(mode_),
            format_func=theme.MODES.get,
            horizontal=True,
            key="theme-mode",
            help="Match device follows the light or dark setting of Windows, macOS, Android or iOS",
        )
        show_bg = st.toggle(
            "Psychrometric chart in page headers",
            value=background,
            key="theme-bg",
            help="Relative-humidity curves (Tetens equation) and the 0.8–1.2 kPa VPD band, drawn across the "
            "top of each page; the Overview marks your latest greenhouse reading on it",
        )
        if (picked, show_bg, picked_mode) != (current, background, mode_):
            theme.choose(picked, show_bg, picked_mode)
        swatches = "".join(
            f'<span title="{n}" style="display:inline-flex;align-items:center;gap:6px;margin:0 14px 6px 0;font-size:0.85rem">'
            f'<span style="width:18px;height:18px;border-radius:3px;background:{t.light.background};border:5px solid {t.light.primary}"></span>'
            f'<span style="width:18px;height:18px;border-radius:3px;background:{t.dark.background};border:5px solid {t.dark.primary}"></span>'
            f"{n}</span>"
            for n, t in theme.THEMES.items()
        )
        st.html(f"<div>{swatches}</div>")
        st.caption(
            "Each theme has a light and a dark version (swatches above). The choice is remembered in this browser."
        )
    else:
        st.write("Colour themes are not available with this version of Streamlit; the app uses its default colours.")
        show_bg = st.toggle("Psychrometric chart in page headers", value=background, key="theme-bg")
        if show_bg != background:
            theme.choose(current, show_bg, mode_)

with data_tab:
    st.subheader("Backup and restore", anchor=False)
    st.write(f"Records are stored in {s.describe()}.")
    if s.backend == "SQLite":
        st.warning(
            "On hosts with temporary disks, such as Streamlit Community Cloud, this file is reset when the app restarts. "
            "Keep regular backups, or connect a free PostgreSQL database (Supabase or Neon) by setting DATABASE_URL in "
            "the app's secrets; see the README. Restore a backup there to move your records.",
        )
    else:
        st.caption("Permanent storage. Backups are still useful before large changes.")
    counts = {c: s.count(c) for c in COLLECTIONS}
    st.caption(f"{sum(counts.values())} records in {sum(1 for n in counts.values() if n)} collections.")

    c = st.columns(2)
    with c[0]:
        st.download_button(
            "Download backup (JSON)",
            json.dumps(export_backup(s), ensure_ascii=False, indent=2),
            file_name=f"agroclimatic-backup-{date.today().isoformat()}.json",
            mime="application/json",
            type="primary",
        )
    with c[1]:
        upload = st.file_uploader(
            "Restore from a backup file",
            type=["json"],
            help="Adds or updates records by id; records not in the file are kept. Backups from the "
            "earlier web/Android version of AgroClimatic are accepted.",
        )
    if upload is not None and st.button("Restore this file"):
        try:
            report = restore_backup(s, json.loads(upload.getvalue().decode("utf-8")))
        except json.JSONDecodeError:
            st.error("That file is not valid JSON.")
        except ValueError as e:
            st.error(str(e))
        else:
            msg = f"Restored {report.restored} record{'s' if report.restored != 1 else ''}."
            if report.skipped:
                col, rid, reason = report.skipped[0]
                msg += f" {len(report.skipped)} skipped because of invalid values (first: {col} {rid}: {reason})."
            flash(msg)
            st.rerun()

    st.subheader("Example records", anchor=False)
    examples, needed = split_examples(s)
    if examples or needed:
        n_examples = len(examples) + len(needed)
        st.write(
            f"{n_examples} example record{'s are' if n_examples != 1 else ' is'} included so every tool can be explored."
        )
        with st.popover("Remove example records"):
            st.write(
                f"Delete {len(examples)} example record{'s' if len(examples) != 1 else ''}? Your own records are kept."
            )
            if needed:
                names = [example_name(col, r) for col, r in needed]
                st.write(
                    f"{len(needed)} stay{'s' if len(needed) == 1 else ''}, as your own from now on, because you changed "
                    f"{'it' if len(needed) == 1 else 'them'} or your records belong to {'it' if len(needed) == 1 else 'them'}: "
                    + "; ".join(names[:6])
                    + (f" and {len(names) - 6} more." if len(names) > 6 else ".")
                )
            if st.button("Remove", type="primary"):
                removed, kept = remove_examples(s)
                flash(
                    f"Removed {removed} example record{'s' if removed != 1 else ''}."
                    + (f" Kept {kept} that your own data needs." if kept else "")
                )
                st.rerun()
    else:
        st.write("No example records.")
        if st.button("Load example records", help="Adds examples only to collections that are empty."):
            load_examples(s)
            flash("Example records loaded.")
            st.rerun()


with account_tab:
    user = current_user()
    if accounts_enabled() and user:
        acc = accounts_store()
        st.subheader("Account", anchor=False)
        st.write(
            f"Signed in as **{user['username']}** ({user['role']})"
            + (f" · {user['email']}" if user.get("email") else "")
            + " · workspace "
            + ("shared with the administrator" if user["workspace"] == DEFAULT_WORKSPACE else f"`{user['workspace']}`")
        )
        with st.expander("Change my password"):
            with st.form("pw-change", clear_on_submit=True):
                old = st.text_input("Current password", type="password", autocomplete="current-password")
                new = st.text_input("New password", type="password", autocomplete="new-password")
                new2 = st.text_input("Repeat new password", type="password", autocomplete="new-password")
                if st.form_submit_button("Change password", type="primary"):
                    if not verify_password(old, acc.get_user(user["username"])["hash"]):
                        st.error("The current password is not correct.")
                    elif new != new2:
                        st.error("The new passwords do not match.")
                    else:
                        try:
                            fresh = set_password(acc, user["username"], new)
                        except AccountError as e:
                            st.error(str(e))
                        else:
                            from agroclimatic.ui.auth import _secret, make_user_token, session_days

                            token = make_user_token(_secret(), fresh, days=session_days(fresh))
                            st.session_state.update(_user=fresh, _set_cookie=token)
                            flash("Password changed. Other browsers signed in to this account are signed out.")
                            st.rerun()

        if user["role"] == "admin":
            st.subheader("Users", anchor=False)
            users = acc.list_users()
            st.dataframe(
                [
                    {
                        "Username": u["username"],
                        "Role": u["role"],
                        "Email": u.get("email", ""),
                        "Data": "shared (administrator's)" if u["workspace"] == DEFAULT_WORKSPACE else "own workspace",
                        "Created": u.get("createdAt", "")[:10],
                    }
                    for u in users
                ],
                hide_index=True,
            )
            with st.expander("Add a user"):
                with st.form("user-add", clear_on_submit=True):
                    c = row(2)
                    name = c[0].text_input("Username", placeholder="asha")
                    pw = c[1].text_input(
                        "Temporary password", type="password", autocomplete="new-password", help="At least 8 characters"
                    )
                    c = row(2)
                    role = c[0].selectbox("Role", ["user", "admin"], help="Administrators manage users.")
                    shared = c[1].radio(
                        "Data",
                        ["shared", "own"],
                        format_func={"shared": "Share the administrator's records", "own": "Own separate records"}.get,
                        horizontal=True,
                    )
                    if st.form_submit_button("Add user", type="primary"):
                        try:
                            new_user = create_user(
                                acc, name, pw, role, DEFAULT_WORKSPACE if shared == "shared" else None
                            )
                        except AccountError as e:
                            st.error(str(e))
                        else:
                            flash(
                                f"Added {new_user['username']}. Give them the temporary password to sign in and change it."
                            )
                            st.rerun()
            others = [u["username"] for u in users if u["username"] != user["username"]]
            if others:
                with st.expander("Reset a password or remove a user"):
                    who = st.selectbox("User", others)
                    with st.form("user-reset", clear_on_submit=True):
                        pw = st.text_input("New password", type="password", autocomplete="new-password")
                        if st.form_submit_button("Set password"):
                            try:
                                set_password(acc, who, pw)
                            except AccountError as e:
                                st.error(str(e))
                            else:
                                flash(f"New password set for {who}; their other sign-ins end.")
                                st.rerun()
                    with st.popover("Remove user"):
                        st.write(
                            f"Remove **{who}**? Their sign-in stops working. Records they entered stay in the workspace."
                        )
                        if st.button("Remove", type="primary", key="user-remove"):
                            try:
                                delete_user(acc, who, user["username"])
                            except AccountError as e:
                                st.error(str(e))
                            else:
                                flash(f"Removed {who}.")
                                st.rerun()

    if password_enabled():
        st.subheader("Sign-in", anchor=False)
        from agroclimatic.ui.auth import session_days

        st.write(f"This browser stays signed in for {session_days(user)} days. Sign out on shared or public computers.")
        if st.button("Sign out"):
            sign_out()

    if not ((accounts_enabled() and user) or password_enabled()):
        st.write("Sign-in is switched off on this server (AGROCLIMATIC_NO_LOGIN).")

with about_tab:
    st.caption(f"AgroClimatic {__version__} · Python / Streamlit · units: SI (°C, kPa, mS cm⁻¹, mm, cm, g).")

    st.subheader("Research assistant", anchor=False)
    st.write(
        f"Connected to Google Gemini (`{model()}`). Questions include a summary of your records."
        if ai_enabled()
        else "Offline: answers come from your records and a small built-in reference. Set GEMINI_API_KEY (environment "
        "variable or `.streamlit/secrets.toml`) to enable open questions."
    )
