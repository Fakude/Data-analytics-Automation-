"""Session management endpoints."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse

import services.session_manager as sm
from services.models import SessionInfo

router = APIRouter(prefix="/api/session", tags=["session"])


@router.post("/create", response_model=SessionInfo)
def create_session():
    """Create a new session and return its ID."""
    session_id = sm.create_session()
    return SessionInfo(session_id=session_id, has_data=False)


@router.get("/{session_id}", response_model=SessionInfo)
def get_session_info(session_id: str):
    """Return metadata about a session."""
    session = sm.get_session(session_id)
    if session is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Create a new session and re-upload your data.",
            },
        )
    df = session.get("df")
    return SessionInfo(
        session_id=session_id,
        filename=session.get("filename"),
        row_count=len(df) if df is not None else None,
        column_count=len(df.columns) if df is not None else None,
        has_data=df is not None,
    )


@router.delete("/{session_id}")
def clear_session(session_id: str):
    """Clear a session and delete all associated temp files."""
    sm.delete_session(session_id)
    return {"message": "Session cleared successfully.", "session_id": session_id}


@router.post("/cleanup/expired")
def cleanup_expired():
    """Remove all expired sessions (admin utility)."""
    count = sm.cleanup_expired_sessions()
    return {"message": f"Removed {count} expired session(s).", "count": count}
