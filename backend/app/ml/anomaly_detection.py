import pandas as pd
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler

MIN_ROWS_REQUIRED = 10


class InsufficientDataError(Exception):
    pass


class InvalidColumnError(Exception):
    pass


def detect_anomalies(df: pd.DataFrame, columns: list[str], contamination: float = 0.05) -> dict:
    for col in columns:
        if col not in df.columns:
            raise InvalidColumnError(f"Column '{col}' does not exist in this dataset")

    numeric = df[columns].apply(pd.to_numeric, errors="coerce")
    valid_mask = numeric.notna().all(axis=1)
    working = numeric[valid_mask]

    if len(working) < MIN_ROWS_REQUIRED:
        raise InsufficientDataError(
            f"Need at least {MIN_ROWS_REQUIRED} complete rows across {columns} to detect anomalies "
            f"responsibly; only {len(working)} are available."
        )

    # Standardize first - LOF is density/distance-based, so columns on very
    # different scales (e.g. revenue in thousands vs. a 1-5 rating) would
    # otherwise let the largest-magnitude column dominate the distance calc.
    scaled = StandardScaler().fit_transform(working)

    # n_neighbors must stay genuinely "local" - too close to len(working) and
    # a single extreme outlier's distance gets smeared across nearly every
    # point's neighborhood, which can paradoxically make a normal boundary
    # point score as more anomalous than the real outlier. Capping at ~half
    # the sample (and never below 5) keeps the density estimate local.
    n_neighbors = max(5, min(20, len(working) // 2))
    model = LocalOutlierFactor(contamination=contamination, n_neighbors=n_neighbors)
    predictions = model.fit_predict(scaled)  # -1 = anomaly, 1 = normal
    scores = model.negative_outlier_factor_  # closer to 0 = more normal, more negative = more anomalous

    results = []
    for row_index, is_anomaly, score in zip(working.index, predictions, scores):
        if is_anomaly == -1:
            results.append(
                {
                    "row_index": int(row_index),
                    "anomaly_score": round(float(-score), 4),  # flip sign: higher = more anomalous
                    "values": {col: float(working.loc[row_index, col]) for col in columns},
                }
            )
    results.sort(key=lambda r: r["anomaly_score"], reverse=True)

    return {
        "method": "Local Outlier Factor (unsupervised, multivariate, density-based)",
        "columns_used": columns,
        "rows_evaluated": len(working),
        "rows_skipped_missing_values": int((~valid_mask).sum()),
        "contamination": contamination,
        "anomaly_count": len(results),
        "anomalies": results,
    }
