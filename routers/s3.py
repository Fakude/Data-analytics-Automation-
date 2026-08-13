"""AWS S3 router — pull files from S3, push processed data back."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse

import services.session_manager as sm
from services.s3_connector import S3Error, pull_file, push_file
from services.chart_engine import infer_column_info
from services.file_upload import get_preview
from services.models import DataPreview, S3ConnectRequest, S3ExportRequest

router = APIRouter(prefix="/api/s3", tags=["s3"])


@router.post("/import", response_model=DataPreview)
def s3_import(body: S3ConnectRequest, session_id: str):
    """Pull a CSV/Excel file from S3 and load it into the session."""
    if not sm.session_exists(session_id):
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Reload the page and try again.",
            },
        )

    try:
        df = pull_file(
            access_key_id=body.access_key_id,
            secret_access_key=body.secret_access_key,
            bucket_name=body.bucket_name,
            object_key=body.object_key,
            region=body.region,
        )
    except S3Error as exc:
        return JSONResponse(
            status_code=502,
            content={"error": exc.error, "action": exc.action},
        )

    sm.set_dataframe(session_id, df, f"s3://{body.bucket_name}/{body.object_key}")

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
def s3_export(body: S3ExportRequest):
    """Export the session's DataFrame as CSV to S3."""
    df = sm.get_dataframe(body.session_id)
    if df is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "No data found in session.",
                "action": "Upload or import data before exporting.",
            },
        )

    try:
        rows_written = push_file(
            access_key_id=body.access_key_id,
            secret_access_key=body.secret_access_key,
            bucket_name=body.bucket_name,
            object_key=body.object_key,
            df=df,
            region=body.region,
        )
    except S3Error as exc:
        return JSONResponse(
            status_code=502,
            content={"error": exc.error, "action": exc.action},
        )

    return {
        "message": f"Successfully exported {rows_written} rows to S3.",
        "bucket": body.bucket_name,
        "key": body.object_key,
        "rows_written": rows_written,
    }
