"""Google Sheets connector: OAuth flow + read/write via Sheets API v4."""
import io
import os
import re
from typing import Optional

import pandas as pd
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
]
MAX_ROWS = 100_000

# In-memory store for OAuth state tokens { state: flow }
_pending_flows: dict[str, Flow] = {}


class SheetsError(Exception):
    """Raised when a Sheets operation fails."""
    def __init__(self, error: str, action: str):
        self.error = error
        self.action = action
        super().__init__(error)


# ── OAuth helpers ─────────────────────────────────────────────────────────────

def build_auth_url(redirect_uri: str) -> tuple[str, str]:
    """
    Create an OAuth2 Flow and return (auth_url, state).
    The caller should redirect the user to auth_url.
    """
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")

    if not client_id or not client_secret:
        raise SheetsError(
            error="Google OAuth is not configured on the server.",
            action="Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the .env file and restart.",
        )

    flow = Flow.from_client_config(
        {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uris": [redirect_uri],
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        },
        scopes=SCOPES,
        redirect_uri=redirect_uri,
    )
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    _pending_flows[state] = flow
    return auth_url, state


def exchange_code(state: str, code: str, redirect_uri: str) -> dict:
    """Exchange the authorisation code for credentials. Returns serialisable creds dict."""
    flow = _pending_flows.pop(state, None)
    if flow is None:
        raise SheetsError(
            error="OAuth state mismatch or session expired.",
            action="Please restart the Google authentication flow.",
        )
    try:
        flow.redirect_uri = redirect_uri
        flow.fetch_token(code=code)
        creds = flow.credentials
        return {
            "token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": list(creds.scopes or SCOPES),
        }
    except Exception as exc:
        raise SheetsError(
            error="Failed to exchange the authorisation code with Google.",
            action="Try signing in again. If the problem persists, check your OAuth credentials.",
        ) from exc


# ── Data operations ───────────────────────────────────────────────────────────

def read_sheet(spreadsheet_id: str, range_notation: str, creds_dict: dict) -> pd.DataFrame:
    """Read data from a Google Sheet and return as a DataFrame."""
    creds = _creds_from_dict(creds_dict)
    try:
        service = build("sheets", "v4", credentials=creds)
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=spreadsheet_id, range=range_notation)
            .execute()
        )
    except HttpError as exc:
        _raise_http_error(exc, "read")
    except Exception as exc:
        raise SheetsError(
            error="Could not connect to Google Sheets.",
            action="Check your internet connection and try again.",
        ) from exc

    values = result.get("values", [])
    if not values:
        raise SheetsError(
            error="The specified sheet range is empty.",
            action="Check the spreadsheet ID and range, then try again.",
        )

    # First row = headers
    headers = [str(h).strip() for h in values[0]]
    data_rows = values[1 : MAX_ROWS + 1]

    if not data_rows:
        raise SheetsError(
            error="The sheet has a header row but no data rows.",
            action="Add data below the header row and try again.",
        )

    # Pad rows to header length
    rows = [row + [""] * (len(headers) - len(row)) for row in data_rows]
    df = pd.DataFrame(rows, columns=headers)

    # Type inference
    df = _infer_types(df)
    return df


def write_sheet(
    spreadsheet_id: str,
    sheet_name: str,
    df: pd.DataFrame,
    creds_dict: dict,
) -> int:
    """Write a DataFrame to a Google Sheet. Returns the number of rows written."""
    creds = _creds_from_dict(creds_dict)
    try:
        service = build("sheets", "v4", credentials=creds)
        # Ensure the target sheet/tab exists
        _ensure_sheet_tab(service, spreadsheet_id, sheet_name)

        headers = df.columns.tolist()
        rows = df.head(MAX_ROWS).values.tolist()

        # Convert all values to strings for the API
        def _str(v):
            if v is None or (isinstance(v, float) and (v != v)):
                return ""
            return str(v)

        body = {
            "values": [[_str(h) for h in headers]]
            + [[_str(c) for c in row] for row in rows]
        }

        range_name = f"{sheet_name}!A1"
        service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range=range_name,
            valueInputOption="RAW",
            body=body,
        ).execute()

        return len(rows)
    except SheetsError:
        raise
    except HttpError as exc:
        _raise_http_error(exc, "write")
    except Exception as exc:
        raise SheetsError(
            error="Failed to write data to Google Sheets.",
            action="Check your permissions for this spreadsheet and try again.",
        ) from exc


# ── Internal helpers ──────────────────────────────────────────────────────────

def _creds_from_dict(d: dict) -> Credentials:
    return Credentials(
        token=d.get("token"),
        refresh_token=d.get("refresh_token"),
        token_uri=d.get("token_uri", "https://oauth2.googleapis.com/token"),
        client_id=d.get("client_id"),
        client_secret=d.get("client_secret"),
        scopes=d.get("scopes", SCOPES),
    )


def _ensure_sheet_tab(service, spreadsheet_id: str, sheet_name: str) -> None:
    """Create a new tab if it doesn't already exist."""
    meta = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    existing = [s["properties"]["title"] for s in meta.get("sheets", [])]
    if sheet_name not in existing:
        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"addSheet": {"properties": {"title": sheet_name}}}]},
        ).execute()


def _infer_types(df: pd.DataFrame) -> pd.DataFrame:
    """Attempt numeric and datetime conversion on each column."""
    for col in df.columns:
        # Try numeric
        converted = pd.to_numeric(df[col], errors="coerce")
        if converted.notna().mean() > 0.7:
            df[col] = converted
            continue
        # Try datetime
        try:
            converted_dt = pd.to_datetime(df[col], infer_datetime_format=True, errors="coerce")
            if converted_dt.notna().mean() > 0.7:
                df[col] = converted_dt
        except Exception:
            pass
    return df


def _raise_http_error(exc: HttpError, operation: str) -> None:
    status = exc.resp.status if exc.resp else 0
    messages = {
        400: ("Invalid request to Google Sheets API.", "Check the spreadsheet ID and range notation."),
        401: ("Google authentication failed or expired.", "Re-authenticate with Google and try again."),
        403: ("Permission denied on this Google Sheet.", "Make sure you have edit access to the spreadsheet."),
        404: ("Spreadsheet not found.", "Check that the spreadsheet ID is correct and the sheet exists."),
        429: ("Google Sheets API rate limit exceeded.", "Wait a few seconds and try again."),
    }
    error, action = messages.get(
        status,
        (f"Google Sheets API error ({status}) during {operation}.", "Try again. If the error persists, check your credentials."),
    )
    raise SheetsError(error=error, action=action) from exc


def extract_spreadsheet_id(url_or_id: str) -> str:
    """Extract the spreadsheet ID from a Google Sheets URL or return the raw ID."""
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url_or_id)
    if match:
        return match.group(1)
    # Assume it's already an ID
    return url_or_id.strip()
