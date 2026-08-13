"""In-memory session manager with temp file cleanup.

Keyed by UUID session IDs. Each session stores:
  - dataframe (pandas DataFrame)
  - filename (original upload name)
  - temp_dir (path to temp files for this session)
  - chart_types (dict of chart_id -> current chart type override)
  - created_at (float timestamp)

Redis-ready: replace the in-memory dict with Redis calls using
the same interface (get_session / set_session / delete_session).
"""
import os
import shutil
import tempfile
import time
import uuid
from typing import Any, Optional

import pandas as pd

# Session store: { session_id: { ...session data... } }
_sessions: dict[str, dict[str, Any]] = {}

SESSION_TTL = int(os.getenv("SESSION_TTL_SECONDS", "3600"))


def create_session() -> str:
    """Create a new blank session and return its ID."""
    session_id = str(uuid.uuid4())
    temp_dir = tempfile.mkdtemp(prefix=f"daa_{session_id[:8]}_")
    _sessions[session_id] = {
        "df": None,
        "filename": None,
        "temp_dir": temp_dir,
        "chart_types": {},
        "created_at": time.time(),
    }
    return session_id


def get_session(session_id: str) -> Optional[dict[str, Any]]:
    """Return session data or None if not found / expired."""
    session = _sessions.get(session_id)
    if session is None:
        return None
    # TTL check
    if time.time() - session["created_at"] > SESSION_TTL:
        delete_session(session_id)
        return None
    return session


def set_dataframe(session_id: str, df: pd.DataFrame, filename: str) -> None:
    """Store a DataFrame into a session."""
    session = _sessions.get(session_id)
    if session is None:
        raise KeyError(f"Session {session_id} not found.")
    session["df"] = df
    session["filename"] = filename
    session["chart_types"] = {}  # reset overrides on new data
    session["created_at"] = time.time()  # refresh TTL


def get_dataframe(session_id: str) -> Optional[pd.DataFrame]:
    """Retrieve the DataFrame for a session."""
    session = get_session(session_id)
    if session is None:
        return None
    return session.get("df")


def set_chart_type(session_id: str, chart_id: str, chart_type: str) -> None:
    """Override the chart type for a specific chart."""
    session = get_session(session_id)
    if session is None:
        raise KeyError(f"Session {session_id} not found.")
    session["chart_types"][chart_id] = chart_type


def get_chart_type_overrides(session_id: str) -> dict[str, str]:
    """Get all chart type overrides for a session."""
    session = get_session(session_id)
    if session is None:
        return {}
    return session.get("chart_types", {})


def delete_session(session_id: str) -> None:
    """Delete a session and remove all its temp files."""
    session = _sessions.pop(session_id, None)
    if session:
        temp_dir = session.get("temp_dir")
        if temp_dir and os.path.isdir(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)


def cleanup_expired_sessions() -> int:
    """Remove all expired sessions. Returns count removed."""
    now = time.time()
    expired = [
        sid for sid, s in list(_sessions.items())
        if now - s["created_at"] > SESSION_TTL
    ]
    for sid in expired:
        delete_session(sid)
    return len(expired)


def session_exists(session_id: str) -> bool:
    return get_session(session_id) is not None
