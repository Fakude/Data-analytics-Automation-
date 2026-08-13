"""File upload router — handles upload, validation, parsing, and preview."""
import os

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse

import services.session_manager as sm
from services.file_upload import FileValidationError, parse_file, validate_file, get_preview
from services.chart_engine import infer_column_info
from services.models import DataPreview

MAX_SIZE_BYTES = int(os.getenv("MAX_UPLOAD_SIZE_MB", "100")) * 1024 * 1024

router = APIRouter(prefix="/api/upload", tags=["upload"])


@router.post("/", response_model=DataPreview)
async def upload_file(
    file: UploadFile = File(...),
    session_id: str = Form(...),
):
    """
    Upload a CSV or Excel file.

    Returns a DataPreview (first 50 rows + column metadata).
    The DataFrame is stored in the session but the dashboard is NOT generated
    until the user confirms via POST /api/dashboard/confirm/{session_id}.
    """
    # Validate session
    if not sm.session_exists(session_id):
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Refresh the page to start a new session.",
            },
        )

    filename = file.filename or "upload"
    content = await file.read()

    # Validate before parsing — raises FileValidationError on failure
    try:
        validate_file(filename, content)
        df = parse_file(filename, content)
    except FileValidationError as exc:
        return JSONResponse(
            status_code=422,
            content={"error": exc.error, "action": exc.action},
        )

    # Store in session
    sm.set_dataframe(session_id, df, filename)

    # Build preview
    preview_rows = get_preview(df)
    col_info = infer_column_info(df)

    return DataPreview(
        session_id=session_id,
        columns=list(df.columns),
        rows=preview_rows,
        total_rows=len(df),
        column_info=col_info,
    )
