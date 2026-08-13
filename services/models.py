"""Pydantic models shared across the application."""
from typing import Any, Optional
from pydantic import BaseModel


class ErrorResponse(BaseModel):
    error: str
    action: str


class ColumnInfo(BaseModel):
    name: str
    dtype: str
    chart_type: str  # "bar", "line", "pie"
    sample_values: list[Any]


class DataPreview(BaseModel):
    session_id: str
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int
    column_info: list[ColumnInfo]


class ChartDataset(BaseModel):
    label: str
    data: list[Any]
    background_colors: Optional[list[str]] = None
    border_color: Optional[str] = None


class ChartData(BaseModel):
    chart_id: str
    title: str
    chart_type: str          # current render type
    suggested_type: str      # original auto-detected type
    labels: list[Any]
    datasets: list[ChartDataset]


class DashboardResponse(BaseModel):
    session_id: str
    charts: list[ChartData]
    row_count: int
    column_count: int


class SessionInfo(BaseModel):
    session_id: str
    filename: Optional[str] = None
    row_count: Optional[int] = None
    column_count: Optional[int] = None
    has_data: bool = False


class S3ConnectRequest(BaseModel):
    access_key_id: str
    secret_access_key: str
    bucket_name: str
    object_key: str
    region: str = "us-east-1"


class S3ExportRequest(BaseModel):
    access_key_id: str
    secret_access_key: str
    bucket_name: str
    object_key: str
    region: str = "us-east-1"
    session_id: str


class SheetsImportRequest(BaseModel):
    spreadsheet_id: str
    range_notation: str = "A1:ZZZ100001"
    session_id: Optional[str] = None


class SheetsExportRequest(BaseModel):
    spreadsheet_id: str
    sheet_name: str = "Dashboard Export"
    session_id: str


class ChartTypeUpdateRequest(BaseModel):
    session_id: str
    chart_id: str
    chart_type: str  # "bar", "line", or "pie"
