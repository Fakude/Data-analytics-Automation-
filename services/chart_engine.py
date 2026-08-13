"""Chart engine: infers chart types from DataFrame columns and builds Chart.js payloads."""
import math
import hashlib
from typing import Any

import pandas as pd
import numpy as np

from services.models import ChartData, ChartDataset, ColumnInfo

# How many unique values a categorical column may have to qualify for a pie chart
PIE_CARDINALITY_MAX = 12
# Maximum number of data points rendered per chart (performance guard)
MAX_DATA_POINTS = 500

# Colour palette (Chart.js compatible)
_PALETTE = [
    "#4361EE", "#F72585", "#4CC9F0", "#7209B7", "#3A0CA3",
    "#560BAD", "#480CA8", "#3F37C9", "#4895EF", "#4CC9F0",
    "#F72585", "#B5179E", "#7209B7", "#3A0CA3", "#560BAD",
]


# ── Public API ────────────────────────────────────────────────────────────────

def infer_column_info(df: pd.DataFrame) -> list[ColumnInfo]:
    """Return metadata for each column including the auto-detected chart type."""
    result = []
    for col in df.columns:
        series = df[col].dropna()
        dtype_str = _dtype_label(series)
        chart_type = _suggest_chart_type(series)
        sample = [_safe(v) for v in series.head(5).tolist()]
        result.append(ColumnInfo(
            name=col,
            dtype=dtype_str,
            chart_type=chart_type,
            sample_values=sample,
        ))
    return result


def build_dashboard(
    df: pd.DataFrame,
    chart_type_overrides: dict[str, str] | None = None,
) -> list[ChartData]:
    """
    Build a list of ChartData payloads from a DataFrame.

    chart_type_overrides: { chart_id: "bar"|"line"|"pie" }
    """
    overrides = chart_type_overrides or {}
    charts: list[ChartData] = []

    numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    datetime_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
    categorical_cols = [
        c for c in df.columns
        if not pd.api.types.is_numeric_dtype(df[c])
        and not pd.api.types.is_datetime64_any_dtype(df[c])
    ]

    # Try to detect an index / label column (first non-numeric column)
    label_col = categorical_cols[0] if categorical_cols else None

    # 1. Time-series charts — one line per numeric column, x = datetime column
    for dt_col in datetime_cols:
        chart_id = _chart_id(dt_col)
        labels = _sample_series(df[dt_col].dt.strftime("%Y-%m-%d"))
        datasets = []
        for n_col in numeric_cols:
            color = _color(n_col)
            datasets.append(ChartDataset(
                label=n_col,
                data=_sample_series(df[n_col]),
                border_color=color,
                background_colors=[color + "33"],
            ))
        if not datasets:
            continue
        suggested = "line"
        charts.append(ChartData(
            chart_id=chart_id,
            title=f"{dt_col} — Time Series",
            chart_type=overrides.get(chart_id, suggested),
            suggested_type=suggested,
            labels=[_safe(v) for v in labels],
            datasets=datasets,
        ))

    # 2. Bar charts — one per numeric column (labelled by the label column or row index)
    for n_col in numeric_cols:
        chart_id = _chart_id(n_col)
        if label_col:
            raw_labels = _sample_series(df[label_col])
        else:
            raw_labels = list(range(1, min(len(df), MAX_DATA_POINTS) + 1))

        values = _sample_series(df[n_col])
        color = _color(n_col)
        suggested = "bar"
        charts.append(ChartData(
            chart_id=chart_id,
            title=n_col,
            chart_type=overrides.get(chart_id, suggested),
            suggested_type=suggested,
            labels=[_safe(v) for v in raw_labels],
            datasets=[ChartDataset(
                label=n_col,
                data=[_safe(v) for v in values],
                background_colors=[color + "99"] * len(values),
                border_color=color,
            )],
        ))

    # 3. Pie charts — low-cardinality categorical columns (value_counts)
    for cat_col in categorical_cols:
        if cat_col == label_col:
            continue  # already used as labels
        series = df[cat_col].dropna()
        n_unique = series.nunique()
        if n_unique < 2 or n_unique > PIE_CARDINALITY_MAX:
            continue
        chart_id = _chart_id(cat_col)
        counts = series.value_counts()
        labels = counts.index.tolist()
        values = counts.values.tolist()
        colors = [_PALETTE[i % len(_PALETTE)] for i in range(len(labels))]
        suggested = "pie"
        charts.append(ChartData(
            chart_id=chart_id,
            title=f"{cat_col} Distribution",
            chart_type=overrides.get(chart_id, suggested),
            suggested_type=suggested,
            labels=[str(l) for l in labels],
            datasets=[ChartDataset(
                label=cat_col,
                data=values,
                background_colors=colors,
            )],
        ))

    return charts


# ── Internal helpers ──────────────────────────────────────────────────────────

def _suggest_chart_type(series: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(series):
        return "line"
    if pd.api.types.is_numeric_dtype(series):
        return "bar"
    n_unique = series.nunique()
    if 2 <= n_unique <= PIE_CARDINALITY_MAX:
        return "pie"
    return "bar"


def _dtype_label(series: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    return "text"


def _sample_series(series: pd.Series) -> list:
    """Down-sample to MAX_DATA_POINTS to keep chart payloads lean."""
    if len(series) > MAX_DATA_POINTS:
        step = len(series) // MAX_DATA_POINTS
        series = series.iloc[::step].head(MAX_DATA_POINTS)
    return series.tolist()


def _safe(value: Any) -> Any:
    """Convert numpy / pandas types to plain Python; replace NaN/Inf with None."""
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        v = float(value)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(value, (np.bool_,)):
        return bool(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _chart_id(col_name: str) -> str:
    """Stable, URL-safe chart ID derived from column name."""
    h = hashlib.md5(col_name.encode()).hexdigest()[:8]
    safe = "".join(c if c.isalnum() else "_" for c in col_name)[:24]
    return f"{safe}_{h}"


def _color(col_name: str) -> str:
    idx = int(hashlib.md5(col_name.encode()).hexdigest(), 16) % len(_PALETTE)
    return _PALETTE[idx]
