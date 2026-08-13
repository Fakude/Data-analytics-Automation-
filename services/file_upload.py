"""File upload validation and parsing service."""
import io
import os
from typing import Optional

import pandas as pd

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
MAX_SIZE_BYTES = int(os.getenv("MAX_UPLOAD_SIZE_MB", "100")) * 1024 * 1024
PREVIEW_ROWS = 50


class FileValidationError(Exception):
    """Raised when a file fails format or size validation."""
    def __init__(self, error: str, action: str):
        self.error = error
        self.action = action
        super().__init__(error)


def validate_file(filename: str, content: bytes) -> None:
    """Validate file extension and size. Raises FileValidationError on failure."""
    # Size check
    size = len(content)
    if size == 0:
        raise FileValidationError(
            error="The uploaded file is empty.",
            action="Please upload a CSV or Excel file that contains data.",
        )
    if size > MAX_SIZE_BYTES:
        mb = size / (1024 * 1024)
        raise FileValidationError(
            error=f"File size ({mb:.1f} MB) exceeds the 100 MB limit.",
            action="Please reduce the file size or split it into smaller files before uploading.",
        )

    # Extension check
    ext = _get_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(
            error=f"Unsupported file type: '{ext or 'unknown'}'.",
            action="Please upload a file in CSV (.csv), Excel 2007+ (.xlsx), or Excel 97-2003 (.xls) format.",
        )


def parse_file(filename: str, content: bytes) -> pd.DataFrame:
    """Parse file bytes into a DataFrame. Raises FileValidationError on parse failure."""
    ext = _get_extension(filename)
    buf = io.BytesIO(content)

    try:
        if ext == ".csv":
            df = _parse_csv(buf)
        elif ext == ".xlsx":
            df = pd.read_excel(buf, engine="openpyxl")
        elif ext == ".xls":
            df = pd.read_excel(buf, engine="xlrd")
        else:
            raise FileValidationError(
                error=f"Unsupported file format: {ext}",
                action="Upload a CSV, XLSX, or XLS file.",
            )
    except FileValidationError:
        raise
    except Exception as exc:
        raise FileValidationError(
            error="The file could not be parsed. It may be corrupted or use an unsupported encoding.",
            action="Try re-saving the file in CSV or Excel format and uploading again.",
        ) from exc

    if df.empty or len(df.columns) == 0:
        raise FileValidationError(
            error="The file contains no data or no columns.",
            action="Make sure the file has a header row and at least one data row.",
        )

    # Sanitize column names — ensure they are strings
    df.columns = [str(c).strip() for c in df.columns]

    # Drop completely empty columns/rows
    df = df.dropna(how="all", axis=1).dropna(how="all", axis=0)

    if df.empty:
        raise FileValidationError(
            error="The file contains only empty rows and columns.",
            action="Upload a file with at least one row of non-empty data.",
        )

    return df


def get_preview(df: pd.DataFrame) -> list[list]:
    """Return first PREVIEW_ROWS rows as a list of lists (JSON-serialisable)."""
    preview = df.head(PREVIEW_ROWS)
    # Convert to native Python types so FastAPI can serialise
    return [
        [_to_serialisable(v) for v in row]
        for row in preview.itertuples(index=False, name=None)
    ]


# ── Internal helpers ──────────────────────────────────────────────────────────

def _get_extension(filename: str) -> str:
    _, ext = os.path.splitext(filename.lower())
    return ext


def _parse_csv(buf: io.BytesIO) -> pd.DataFrame:
    """Try several common CSV encodings and delimiters."""
    raw = buf.read()
    encodings = ["utf-8-sig", "utf-8", "latin-1", "cp1252"]
    delimiters = [",", ";", "\t", "|"]

    for enc in encodings:
        for delim in delimiters:
            try:
                text = raw.decode(enc)
                df = pd.read_csv(
                    io.StringIO(text),
                    sep=delim,
                    engine="python",
                    on_bad_lines="skip",
                )
                # Accept if we got more than 1 column or a single column with data
                if len(df.columns) >= 1 and not df.empty:
                    return df
            except Exception:
                continue

    raise FileValidationError(
        error="Could not detect the CSV format (encoding or delimiter).",
        action="Save the file as UTF-8 CSV with comma delimiters and try again.",
    )


def _to_serialisable(value):
    """Convert pandas/numpy types to JSON-safe Python types."""
    import numpy as np
    import math

    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        v = float(value)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if pd.isna(value) if not isinstance(value, (list, dict)) else False:
        return None
    if hasattr(value, "isoformat"):  # datetime / date / Timestamp
        return value.isoformat()
    return value
