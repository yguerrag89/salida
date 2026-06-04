from __future__ import annotations

import os
from pathlib import Path
import json
from typing import Any


def _parse_env_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    key, value = stripped.split("=", 1)
    key = key.strip()
    value = value.strip().strip('"').strip("'")
    return (key, value) if key else None


def _load_env_without_dependency(env_path: Path) -> None:
    try:
        for line in env_path.read_text(encoding="utf-8-sig").splitlines():
            parsed = _parse_env_line(line)
            if not parsed:
                continue
            key, value = parsed
            os.environ.setdefault(key, value)
    except Exception:
        pass


def _load_env_files() -> None:
    """Load .env from the project root and current folder.

    This intentionally does not depend on python-dotenv being installed. If
    the user runs Streamlit with a different Python environment, missing that
    optional dependency should not make the admin app silently publish to
    SQLite.
    """
    project_root = Path(__file__).resolve().parents[1]
    candidates = [
        project_root / ".env",
        Path.cwd() / ".env",
        Path.cwd().parent / ".env",
    ]
    for env_path in candidates:
        try:
            if env_path.exists():
                try:
                    from dotenv import load_dotenv

                    load_dotenv(env_path, override=False)
                except Exception:
                    _load_env_without_dependency(env_path)
        except Exception:
            pass


_load_env_files()


def get_setting(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value not in (None, ""):
        return str(value)
    try:
        import streamlit as st

        secret_value: Any = st.secrets.get(name, default)
        return str(secret_value) if secret_value is not None else default
    except Exception:
        return default


def get_ice_servers() -> list[dict[str, Any]]:
    raw = get_setting("RTC_ICE_SERVERS_JSON")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass
    return [{"urls": ["stun:stun.l.google.com:19302"]}]
