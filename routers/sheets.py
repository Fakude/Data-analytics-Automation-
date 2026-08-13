"""Google Sheets router — OAuth flow, import, and export."""
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

import services.session_manager as sm
from services.gsheets_connector import (
    SheetsError,
    build_auth_url,
    exchange_code,
    extract_spreadsheet_id,
    read_sheet,
    write_sheet,
)
from services.chart_engine import infer_column_info
from services.models import DataPreview, SheetsExportRequest, SheetsImportRequest

router = APIRouter(prefix="/api/sheets", tags=["sheets"])

# In-memory store: { state: session_id }
_oauth_state_to_session: dict[str, str] = {}


def _redirect_uri(request: Request) -> str:
    base = os.getenv("GOOGLE_REDIRECT_URI", "")
    if base:
        return base
    # Fallback: derive from request
    return str(request.base_url).rstrip("/") + "/api/sheets/oauth/callback"


@router.get("/oauth/start")
def start_oauth(request: Request, session_id: str):
    """Redirect user to Google's OAuth consent screen."""
    if not sm.session_exists(session_id):
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Reload the page and try again.",
            },
        )
    try:
        auth_url, state = build_auth_url(_redirect_uri(request))
        _oauth_state_to_session[state] = session_id
        return {"auth_url": auth_url, "state": state}
    except SheetsError as exc:
        return JSONResponse(
            status_code=500,
            content={"error": exc.error, "action": exc.action},
        )


@router.get("/oauth/callback")
def oauth_callback(request: Request, code: str, state: str):
    """Handle Google OAuth callback and store credentials in session."""
    session_id = _oauth_state_to_session.pop(state, None)
    if session_id is None:
        return JSONResponse(
            status_code=400,
            content={
                "error": "OAuth state is invalid or expired.",
                "action": "Please restart the Google sign-in process.",
            },
        )
    try:
        creds = exchange_code(state, code, _redirect_uri(request))
    except SheetsError as exc:
        return JSONResponse(
            status_code=502,
            content={"error": exc.error, "action": exc.action},
        )

    session = sm.get_session(session_id)
    if session is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session expired during OAuth flow.",
                "action": "Reload the page and sign in again.",
            },
        )
    session["google_creds"] = creds

    # Redirect back to the frontend with success flag
    return RedirectResponse(url=f"/?sheets_auth=success&session_id={session_id}")


@router.post("/import", response_model=DataPreview)
def import_sheet(body: SheetsImportRequest):
    """Import data from a Google Sheet into a session."""
    session_id = body.session_id
    if not session_id or not sm.session_exists(session_id):
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Reload the page and authenticate with Google again.",
            },
        )

    session = sm.get_session(session_id)
    creds = session.get("google_creds")
    if not creds:
        return JSONResponse(
            status_code=401,
            content={
                "error": "Not authenticated with Google.",
                "action": "Click 'Connect Google Sheets' and sign in first.",
            },
        )

    spreadsheet_id = extract_spreadsheet_id(body.spreadsheet_id)

    try:
        df = read_sheet(spreadsheet_id, body.range_notation, creds)
    except SheetsError as exc:
        return JSONResponse(
            status_code=502,
            content={"error": exc.error, "action": exc.action},
        )

    sm.set_dataframe(session_id, df, f"sheets:{spreadsheet_id}")

    from services.file_upload import get_preview
    preview_rows = get_preview(df)
    col_info = infer_column_info(df)

    return DataPreview(
        session_id=session_id,
        columns=list(df.columns),
        rows=preview_rows,
        total_rows=len(df),
        column_info=col_info,
    )


@router.post("/export")
def export_sheet(body: SheetsExportRequest):
    """Export the session's DataFrame to a Google Sheet."""
    session = sm.get_session(body.session_id)
    if session is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Reload the page and re-upload your data.",
            },
        )

    creds = session.get("google_creds")
    if not creds:
        return JSONResponse(
            status_code=401,
            content={
                "error": "Not authenticated with Google.",
                "action": "Connect to Google Sheets before exporting.",
            },
        )

    df = sm.get_dataframe(body.session_id)
    if df is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "No data to export.",
                "action": "Upload or import data first.",
            },
        )

    spreadsheet_id = extract_spreadsheet_id(body.spreadsheet_id)

    try:
        rows_written = write_sheet(spreadsheet_id, body.sheet_name, df, creds)
    except SheetsError as exc:
        return JSONResponse(
            status_code=502,
            content={"error": exc.error, "action": exc.action},
        )

    return {
        "message": f"Successfully exported {rows_written} rows to Google Sheets.",
        "spreadsheet_id": spreadsheet_id,
        "sheet_name": body.sheet_name,
        "rows_written": rows_written,
    }
