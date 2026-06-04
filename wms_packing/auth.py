from __future__ import annotations

import json
import os
from typing import Mapping

import streamlit as st


def configured_users() -> dict[str, str]:
    users: dict[str, str] = {}
    try:
        users.update(dict(st.secrets.get("auth", {}).get("users", {})))
    except Exception:
        pass
    raw = os.getenv("OPERATOR_USERS", "")
    if raw:
        users.update(json.loads(raw))
    if not users:
        users["admin"] = "admin"
    return users


def login_box(title: str = "Acceso") -> str | None:
    if st.session_state.get("operator"):
        with st.sidebar:
            st.caption(f"Operador: {st.session_state['operator']}")
            if st.button("Cerrar sesion"):
                st.session_state.pop("operator", None)
                st.rerun()
        return st.session_state["operator"]

    st.title(title)
    users = configured_users()
    username = st.text_input("Usuario")
    password = st.text_input("Password", type="password")
    if st.button("Entrar", type="primary"):
        if users.get(username) == password:
            st.session_state["operator"] = username
            st.rerun()
        else:
            st.error("Usuario o password incorrecto.")
    return None

