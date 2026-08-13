"""Dashboard router — generates and updates Chart.js chart data."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse

import services.session_manager as sm
from services.chart_engine import build_dashboard
from services.models import ChartTypeUpdateRequest, DashboardResponse

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/{session_id}", response_model=DashboardResponse)
def get_dashboard(session_id: str):
    """
    Generate (or re-generate) the dashboard for the session's current DataFrame.
    Applies any chart-type overrides the user has set.
    """
    df = sm.get_dataframe(session_id)
    if df is None:
        return JSONResponse(
            status_code=404,
            content={
                "error": "No data found for this session.",
                "action": "Upload a file or import data before requesting a dashboard.",
            },
        )

    overrides = sm.get_chart_type_overrides(session_id)
    charts = build_dashboard(df, overrides)

    if not charts:
        return JSONResponse(
            status_code=422,
            content={
                "error": "No charts could be generated from this data.",
                "action": "Make sure your file contains at least one numeric column or a low-cardinality categorical column.",
            },
        )

    return DashboardResponse(
        session_id=session_id,
        charts=charts,
        row_count=len(df),
        column_count=len(df.columns),
    )


@router.patch("/chart-type")
def update_chart_type(body: ChartTypeUpdateRequest):
    """
    Override the chart type for a specific chart in a session.
    Valid types: bar, line, pie.
    """
    VALID_TYPES = {"bar", "line", "pie"}
    if body.chart_type not in VALID_TYPES:
        return JSONResponse(
            status_code=422,
            content={
                "error": f"Invalid chart type '{body.chart_type}'.",
                "action": f"Choose one of: {', '.join(sorted(VALID_TYPES))}.",
            },
        )

    if not sm.session_exists(body.session_id):
        return JSONResponse(
            status_code=404,
            content={
                "error": "Session not found or expired.",
                "action": "Reload the page and re-upload your data.",
            },
        )

    sm.set_chart_type(body.session_id, body.chart_id, body.chart_type)
    return {"message": "Chart type updated.", "chart_id": body.chart_id, "chart_type": body.chart_type}
