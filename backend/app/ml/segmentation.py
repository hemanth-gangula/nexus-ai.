import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

MIN_ROWS_REQUIRED = 10


class InsufficientDataError(Exception):
    pass


class InvalidColumnError(Exception):
    pass


def segment(df: pd.DataFrame, columns: list[str], n_clusters: int = 3) -> dict:
    for col in columns:
        if col not in df.columns:
            raise InvalidColumnError(f"Column '{col}' does not exist in this dataset")
    if len(columns) < 1:
        raise InvalidColumnError("At least one column is required for segmentation")

    numeric = df[columns].apply(pd.to_numeric, errors="coerce")
    valid_mask = numeric.notna().all(axis=1)
    working = numeric[valid_mask]

    if len(working) < max(MIN_ROWS_REQUIRED, n_clusters * 2):
        raise InsufficientDataError(
            f"Need at least {max(MIN_ROWS_REQUIRED, n_clusters * 2)} complete rows to form "
            f"{n_clusters} meaningful segments; only {len(working)} are available."
        )

    scaler = StandardScaler()
    scaled = scaler.fit_transform(working)

    model = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    labels = model.fit_predict(scaled)

    silhouette = round(float(silhouette_score(scaled, labels)), 4) if n_clusters > 1 else None

    working_with_labels = working.copy()
    working_with_labels["__cluster__"] = labels
    cluster_profiles = []
    for cluster_id in sorted(set(labels)):
        subset = working_with_labels[working_with_labels["__cluster__"] == cluster_id]
        cluster_profiles.append(
            {
                "cluster_id": int(cluster_id),
                "size": int(len(subset)),
                "mean_values": {col: round(float(subset[col].mean()), 4) for col in columns},
            }
        )

    return {
        "method": "KMeans (standardized features)",
        "columns_used": columns,
        "n_clusters": n_clusters,
        "rows_segmented": len(working),
        "rows_skipped_missing_values": int((~valid_mask).sum()),
        "silhouette_score": silhouette,
        "silhouette_score_explanation": (
            "Ranges -1 to 1; above 0.5 indicates well-separated clusters, near 0 indicates "
            "overlapping clusters, negative suggests clustering may not be meaningful for this data."
        ),
        "cluster_profiles": cluster_profiles,
        "row_cluster_assignments": {int(idx): int(label) for idx, label in zip(working.index, labels)},
    }
