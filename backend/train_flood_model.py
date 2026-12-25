"""Train an event- and spatially-held-out Random Forest from licensed labels."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
from pathlib import Path
from typing import Any


NUMERIC_FEATURES = (
    "rainfall_24h_mm",
    "rainfall_72h_mm",
    "elevation_m",
    "slope_degrees",
    "distance_to_river_km",
    "soil_moisture",
    "drainage_density",
)
CATEGORICAL_FEATURES = ("land_cover",)
REQUIRED_COLUMNS = {
    "event_id",
    "spatial_block_id",
    "observed_at",
    "flooded",
    "label_source",
    "label_license",
    *NUMERIC_FEATURES,
    *CATEGORICAL_FEATURES,
}


class DatasetValidationError(ValueError):
    """Raised when source labels or feature data cannot support a model."""


def load_labeled_rows(path: str | os.PathLike[str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dataset_path = Path(path).expanduser()
    if not dataset_path.is_file():
        raise DatasetValidationError("The configured labeled dataset file does not exist.")
    with dataset_path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            missing = sorted(REQUIRED_COLUMNS - set(reader.fieldnames or []))
            raise DatasetValidationError(
                "Dataset is missing required provenance/feature columns: "
                + ", ".join(missing)
            )
        rows: list[dict[str, Any]] = []
        for line_number, raw in enumerate(reader, start=2):
            event_id = (raw.get("event_id") or "").strip()
            block_id = (raw.get("spatial_block_id") or "").strip()
            label_source = (raw.get("label_source") or "").strip()
            label_license = (raw.get("label_license") or "").strip()
            if not event_id or not block_id or not label_source or not label_license:
                raise DatasetValidationError(
                    f"Row {line_number} is missing event, spatial block, source, or license metadata."
                )
            try:
                observed_at = dt.datetime.fromisoformat(
                    (raw.get("observed_at") or "").replace("Z", "+00:00")
                )
            except ValueError:
                raise DatasetValidationError(
                    f"Row {line_number} has an invalid observed_at timestamp."
                ) from None
            if observed_at.tzinfo is None:
                raise DatasetValidationError(
                    f"Row {line_number} observed_at must include a timezone."
                )
            try:
                label = int(raw.get("flooded", ""))
            except (TypeError, ValueError):
                raise DatasetValidationError(
                    f"Row {line_number} flooded label must be 0 or 1."
                ) from None
            if label not in {0, 1}:
                raise DatasetValidationError(
                    f"Row {line_number} flooded label must be 0 or 1."
                )

            numeric: dict[str, float | None] = {}
            for name in NUMERIC_FEATURES:
                text = (raw.get(name) or "").strip()
                if not text:
                    numeric[name] = None
                    continue
                try:
                    number = float(text)
                except ValueError:
                    raise DatasetValidationError(
                        f"Row {line_number} feature {name} must be numeric or empty."
                    ) from None
                if not math.isfinite(number):
                    raise DatasetValidationError(
                        f"Row {line_number} feature {name} must be finite."
                    )
                numeric[name] = number
            land_cover = (raw.get("land_cover") or "").strip()
            rows.append(
                {
                    "event_id": event_id,
                    "spatial_block_id": block_id,
                    "observed_at": observed_at.astimezone(dt.timezone.utc).isoformat(),
                    "label": label,
                    "label_source": label_source,
                    "label_license": label_license,
                    "features": {**numeric, "land_cover": land_cover or None},
                }
            )

    if len(rows) < 20:
        raise DatasetValidationError("At least 20 labeled observations are required for a research baseline.")
    if len({row["label"] for row in rows}) != 2:
        raise DatasetValidationError("Labeled data must contain both flooded and non-flooded classes.")
    if len({row["event_id"] for row in rows}) < 3:
        raise DatasetValidationError("At least three distinct events are required for event-held-out validation.")
    if len({row["spatial_block_id"] for row in rows}) < 3:
        raise DatasetValidationError("At least three spatial blocks are required for spatially-held-out validation.")
    metadata = {
        "row_count": len(rows),
        "event_count": len({row["event_id"] for row in rows}),
        "spatial_block_count": len({row["spatial_block_id"] for row in rows}),
        "label_sources": sorted({row["label_source"] for row in rows}),
        "label_licenses": sorted({row["label_license"] for row in rows}),
        "class_counts": {
            "not_flooded": sum(row["label"] == 0 for row in rows),
            "flooded": sum(row["label"] == 1 for row in rows),
        },
    }
    return rows, metadata


def _holdout_indices(
    labels: list[int], groups: list[str], splitter: Any, seed_offset: int
) -> tuple[Any, Any]:
    import numpy as np

    for seed in range(seed_offset, seed_offset + 100):
        splitter.random_state = seed
        for train, test in splitter.split(np.zeros(len(labels)), labels, groups):
            if (
                len(set(groups[index] for index in train).intersection(
                    groups[index] for index in test
                )) == 0
                and len(set(labels[index] for index in train)) == 2
                and len(set(labels[index] for index in test)) == 2
            ):
                return train, test
    raise DatasetValidationError(
        "Could not produce a leakage-free holdout containing both classes; add more labeled events and spatial blocks."
    )


def _metrics(labels: Any, predictions: Any) -> dict[str, Any]:
    from sklearn.metrics import (
        accuracy_score,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
    )

    return {
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "confusion_matrix": confusion_matrix(labels, predictions, labels=[0, 1]).tolist(),
    }


def temporal_holdout_indices(rows: list[dict[str, Any]]) -> tuple[list[int], list[int], str]:
    timestamps = [
        dt.datetime.fromisoformat(row["observed_at"])
        for row in rows
    ]
    distinct_times = sorted(set(timestamps))
    if len(distinct_times) < 2:
        raise DatasetValidationError("At least two distinct observation times are required for temporal validation.")
    split_index = min(len(distinct_times) - 1, max(1, int(len(distinct_times) * 0.75)))
    cutoff = distinct_times[split_index]
    event_ranges: dict[str, list[dt.datetime]] = {}
    for row, timestamp in zip(rows, timestamps):
        bounds = event_ranges.setdefault(row["event_id"], [timestamp, timestamp])
        bounds[0] = min(bounds[0], timestamp)
        bounds[1] = max(bounds[1], timestamp)
    train_events = {
        event_id for event_id, (start, end) in event_ranges.items() if end < cutoff
    }
    test_events = {
        event_id for event_id, (start, _) in event_ranges.items() if start >= cutoff
    }
    train = [index for index, row in enumerate(rows) if row["event_id"] in train_events]
    test = [index for index, row in enumerate(rows) if row["event_id"] in test_events]
    if (
        not train
        or not test
        or len({rows[index]["label"] for index in train}) != 2
        or len({rows[index]["label"] for index in test}) != 2
    ):
        raise DatasetValidationError(
            "Could not produce a chronological, event-separated holdout with both classes."
        )
    return train, test, cutoff.isoformat()


def train_model(dataset_path: str | os.PathLike[str], output_dir: str | os.PathLike[str]) -> dict[str, Any]:
    try:
        import joblib
        import pandas as pd
        from sklearn.compose import ColumnTransformer
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.impute import SimpleImputer
        from sklearn.model_selection import GroupShuffleSplit
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import OneHotEncoder
    except ImportError as error:
        raise RuntimeError(
            "Install the optional machine-learning dependencies from backend/requirements-ml.txt."
        ) from error

    rows, source_metadata = load_labeled_rows(dataset_path)
    labels = [row["label"] for row in rows]
    numeric_features = [
        name for name in NUMERIC_FEATURES
        if any(row["features"][name] is not None for row in rows)
    ]
    categorical_features = [
        name for name in CATEGORICAL_FEATURES
        if any(row["features"][name] is not None for row in rows)
    ]
    if not numeric_features and not categorical_features:
        raise DatasetValidationError("No usable predictor features were supplied.")
    x_rows = [
        {name: row["features"][name] for name in (*numeric_features, *categorical_features)}
        for row in rows
    ]
    x_values = pd.DataFrame(x_rows, columns=(*numeric_features, *categorical_features))

    event_split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    event_train, event_test = _holdout_indices(
        labels, [row["event_id"] for row in rows], event_split, 42
    )
    spatial_split = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=142)
    spatial_train, spatial_test = _holdout_indices(
        labels, [row["spatial_block_id"] for row in rows], spatial_split, 142
    )
    temporal_train, temporal_test, temporal_cutoff = temporal_holdout_indices(rows)
    def make_pipeline() -> Any:
        feature_transformer = ColumnTransformer(
            transformers=[
                (
                    "numeric",
                    Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=True))]),
                    numeric_features,
                ),
                (
                    "categorical",
                    Pipeline([
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("encoder", OneHotEncoder(handle_unknown="ignore")),
                    ]),
                    categorical_features,
                ),
            ],
            remainder="drop",
        )
        return Pipeline([
            ("features", feature_transformer),
            ("classifier", RandomForestClassifier(
                n_estimators=300,
                min_samples_leaf=2,
                class_weight="balanced",
                random_state=42,
                n_jobs=1,
            )),
        ])

    def split_rows(indices: Any) -> Any:
        return x_values.iloc[indices]

    event_model = make_pipeline().fit(
        split_rows(event_train), [labels[int(i)] for i in event_train]
    )
    spatial_model = make_pipeline().fit(
        split_rows(spatial_train), [labels[int(i)] for i in spatial_train]
    )
    temporal_model = make_pipeline().fit(
        split_rows(temporal_train), [labels[int(i)] for i in temporal_train]
    )
    event_metrics = _metrics(
        [labels[int(i)] for i in event_test],
        event_model.predict(split_rows(event_test)),
    )
    spatial_metrics = _metrics(
        [labels[int(i)] for i in spatial_test],
        spatial_model.predict(split_rows(spatial_test)),
    )
    temporal_metrics = _metrics(
        [labels[int(i)] for i in temporal_test],
        temporal_model.predict(split_rows(temporal_test)),
    )

    final_model = make_pipeline().fit(x_values, labels)
    output_path = Path(output_dir).expanduser()
    output_path.mkdir(parents=True, exist_ok=True)
    model_path = output_path / "flood-susceptibility-rf.joblib"
    metadata_path = output_path / "validation.json"
    joblib.dump(
        {
            "model": final_model,
            "feature_columns": [*numeric_features, *categorical_features],
            "numeric_features": numeric_features,
            "categorical_features": categorical_features,
        },
        model_path,
    )
    feature_names = final_model.named_steps["features"].get_feature_names_out()
    feature_importances = final_model.named_steps["classifier"].feature_importances_
    metadata = {
        "status": "trained_awaiting_review",
        "model_available": True,
        "predictions_enabled": False,
        "independent_review_required": True,
        "model_name": "Random Forest baseline",
        "model_file": model_path.name,
        "trained_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "feature_columns": [*numeric_features, *categorical_features],
        "missing_value_handling": (
            "Numeric predictors use training-fold median imputation with missingness indicators; "
            "categorical predictors use most-frequent imputation and one-hot encoding."
        ),
        "source_metadata": source_metadata,
        "missing_feature_counts": {
            name: sum(row["features"][name] is None for row in rows)
            for name in (*numeric_features, *categorical_features)
        },
        "validation": {
            "event_held_out": event_metrics,
            "spatial_block_held_out": spatial_metrics,
            "chronological_event_held_out": temporal_metrics,
            "temporal_cutoff_utc": temporal_cutoff,
            "event_groups": len({rows[index]["event_id"] for index in event_test}),
            "spatial_test_blocks": len({rows[index]["spatial_block_id"] for index in spatial_test}),
        },
        "feature_importance": [
            {"feature": str(name), "importance": float(value)}
            for name, value in sorted(
                zip(feature_names, feature_importances),
                key=lambda entry: entry[1],
                reverse=True,
            )
        ],
        "qualification": (
            "Research-only susceptibility classification. It is not a flood forecast, warning, "
            "or a validated operational product. Performance depends on label provenance and coverage."
        ),
    }
    metadata_path.write_text(
        json.dumps(metadata, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return metadata


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=os.environ.get("FLOOD_LABELLED_DATASET"))
    parser.add_argument(
        "--output",
        default=os.environ.get("FLOOD_MODEL_DIRECTORY", "backend/.cache/model"),
    )
    args = parser.parse_args()
    if not args.dataset:
        parser.error("Provide --dataset or configure FLOOD_LABELLED_DATASET with a licensed labeled CSV.")
    result = train_model(args.dataset, args.output)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
