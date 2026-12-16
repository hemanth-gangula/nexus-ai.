import numpy as np
import pandas as pd
from scipy import stats as scipy_stats


def descriptive_stats(df: pd.DataFrame) -> dict:
    numeric_df = df.select_dtypes(include="number")
    columns = {}
    for col in numeric_df.columns:
        series = numeric_df[col].dropna()
        if series.empty:
            continue
        columns[col] = {
            "count": int(series.count()),
            "mean": round(float(series.mean()), 4),
            "std": round(float(series.std()) if len(series) > 1 else 0.0, 4),
            "min": float(series.min()),
            "p25": round(float(series.quantile(0.25)), 4),
            "p50": round(float(series.quantile(0.50)), 4),
            "p75": round(float(series.quantile(0.75)), 4),
            "max": float(series.max()),
            "skewness": round(float(scipy_stats.skew(series)), 4) if len(series) > 2 else 0.0,
        }
    return {"numeric_columns": columns}


def correlation_matrix(df: pd.DataFrame) -> dict:
    numeric_df = df.select_dtypes(include="number")
    if numeric_df.shape[1] < 2:
        return {"columns": list(numeric_df.columns), "values": []}

    corr = numeric_df.corr(numeric_only=True).round(4)
    values = corr.to_numpy()
    values = np.where(np.isnan(values), None, values).tolist()
    return {"columns": list(corr.columns), "values": values}
