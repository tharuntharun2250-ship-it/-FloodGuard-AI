from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parent
NUMERIC_FEATURES = {
    "rainfall_24h_mm",
    "rainfall_72h_mm",
    "elevation_m",
    "slope_degrees",
    "distance_to_river_km",
    "soil_moisture",
    "drainage_density",
}
CATEGORICAL_FEATURES = {"land_cover"}


def _truthy_environment(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _model_directory() -> Path:
    return Path(
        os.environ.get(
            "FLOOD_MODEL_DIRECTORY",
            str(BACKEND_DIR / ".cache" / "model"),
        )
    ).expanduser().resolve()


def _load_metadata() -> tuple[dict[str, Any] | None, Path | None, str | None]:
    directory = _model_directory()
    metadata_path = directory / "validation.json"
    if not metadata_path.is_file():
        return None, None, None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None, "Saved model validation metadata is unreadable."
    if not isinstance(metadata, dict):
        return None, None, "Saved model validation metadata has an invalid format."
    model_file = metadata.get("model_file")
    if not isinstance(model_file, str) or Path(model_file).name != model_file:
        return None, None, "Saved model artifact path is invalid."
    model_path = (directory / model_file).resolve()
    if model_path.parent != directory:
        return None, None, "Saved model artifact path is outside the configured model directory."
    if not model_path.is_file():
        return None, None, "The model artifact referenced by validation metadata is missing."
    return metadata, model_path, None


def get_model_readiness() -> dict[str, Any]:

    report_file = BACKEND_DIR / ".cache" / "research_evaluation.json"

    if report_file.exists():
        try:
            report = json.loads(
                report_file.read_text(encoding="utf-8")
            )

            if (
                not isinstance(report, dict)
                or report.get("report_type") != "offline_research_evaluation"
                or not report.get("validation")
            ):
                raise ValueError("Invalid evaluation report")

            return {
                **report,
                "status": "research_evaluation_available",
                "evaluation_available": True,
                "model_available": False,
                "predictions_enabled": False,
                "prediction": None,
                "reason": (
                    "Offline training and evaluation completed. "
                    "The executable model is not loaded. "
                    "Live predictions remain disabled."
                ),
                "required_evidence": [
                    "Independent scientific and licensing review.",
                    "Recent-event and external geographic validation.",
                    "Compatible approved model execution environment."
                ]
            }

        except (OSError, ValueError):
            return {
                "status": "evaluation_report_unavailable",
                "evaluation_available": False,
                "model_available": False,
                "predictions_enabled": False,
                "prediction": None,
                "reason": "Research evaluation report is unreadable."
            }


    metadata, model_path, artifact_error = _load_metadata()
    if artifact_error:
        return {
            "status": "model_artifact_unavailable",
            "model_available": False,
            "predictions_enabled": False,
            "prediction": None,
            "reason": artifact_error,
            "required_evidence": [
                "Restore the local model artifact and its validation metadata from the same trusted training run.",
            ],
        }
    if metadata is not None and model_path is not None:
        reviewed = _truthy_environment("FLOOD_MODEL_REVIEWED")
        prediction_opt_in = _truthy_environment("FLOOD_MODEL_PREDICTIONS_ENABLED")
        enabled = (
            metadata.get("status") == "trained_awaiting_review"
            and reviewed
            and prediction_opt_in
            and bool(metadata.get("validation"))
        )
        return {
            **metadata,
            "status": "research_model_enabled" if enabled else "trained_awaiting_independent_review",
            "model_available": True,
            "predictions_enabled": enabled,
            "prediction": None,
            "reason": (
                "The saved research model passed recorded event-held-out and spatial-block-held-out evaluations."
                if enabled
                else "A research model artifact exists, but predictions remain disabled until independent label/license and validation review is explicitly enabled."
            ),
            "required_evidence": (
                []
                if enabled
                else [
                    "Independently verify label provenance, licensing, event dates, and spatial coverage.",
                    "Review event-held-out and spatial-block-held-out metrics and error patterns.",
                    "Set FLOOD_MODEL_REVIEWED=true and FLOOD_MODEL_PREDICTIONS_ENABLED=true only after that review.",
                ]
            ),
        }

    dataset_value = os.environ.get("FLOOD_LABELLED_DATASET", "").strip()
    reason = (
        "No independently validated flood-extent training labels are configured. "
        "Rainfall estimates and unvalidated radar-change candidates are not ground truth."
    )
    status = "awaiting_validated_labels"
    if dataset_value and not Path(dataset_value).expanduser().is_file():
        status = "configured_dataset_missing"
        reason = "The configured labeled dataset is not an available file."
    elif dataset_value:
        status = "dataset_ready_for_review"
        reason = (
            "A labeled CSV is configured, but no model has been trained. "
            "Validate the labels and license before running the documented training pipeline."
        )
    return {
        "status": status,
        "model_available": False,
        "predictions_enabled": False,
        "prediction": None,
        "reason": reason,
        "required_evidence": [
            "Licensed, independently verified inundation labels linked to location and acquisition time.",
            "Event-separated training and validation data with documented provenance.",
            "Out-of-event and spatial-block performance and limitations reviewed before any predictions.",
            "Prepare the documented CSV schema and run backend/train_flood_model.py.",
        ],
    }


def predict_susceptibility(features: Any) -> dict[str, Any]:
    readiness = get_model_readiness()
    if not readiness["predictions_enabled"]:
        raise RuntimeError("Predictions are disabled until a reviewed model is explicitly enabled.")
    if not isinstance(features, dict):
        raise ValueError("features must be a JSON object.")
    metadata, model_path, error = _load_metadata()
    if error or metadata is None or model_path is None:
        raise RuntimeError(error or "A trained model is unavailable.")
    feature_columns = metadata.get("feature_columns")
    if not isinstance(feature_columns, list) or not feature_columns:
        raise RuntimeError("The saved model feature schema is invalid.")
    if set(features) - set(feature_columns):
        raise ValueError("Input contains features not used by the trained model.")

    row: dict[str, Any] = {}
    missing: list[str] = []
    for name in feature_columns:
        value = features.get(name)
        if value is None or value == "":
            row[name] = None
            missing.append(name)
            continue
        if name in NUMERIC_FEATURES:
            if isinstance(value, bool):
                raise ValueError(f"{name} must be a finite number.")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{name} must be a finite number.") from None
            if not math.isfinite(number):
                raise ValueError(f"{name} must be a finite number.")
            if name in {"rainfall_24h_mm", "rainfall_72h_mm", "slope_degrees", "distance_to_river_km", "soil_moisture", "drainage_density"} and number < 0:
                raise ValueError(f"{name} cannot be negative.")
            if name == "slope_degrees" and number > 90:
                raise ValueError("slope_degrees must be between 0 and 90.")
            row[name] = number
        elif name in CATEGORICAL_FEATURES:
            if not isinstance(value, str) or len(value) > 80:
                raise ValueError(f"{name} must be a short category label.")
            row[name] = value
        else:
            raise RuntimeError("The trained model contains an unsupported feature.")
    if len(missing) == len(feature_columns):
        raise ValueError("Provide at least one usable model input feature.")

    try:
        import joblib
        import pandas as pd
        bundle = joblib.load(model_path)
    except ImportError as error:
        raise RuntimeError("Install the optional machine-learning dependencies.") from error
    model = bundle.get("model") if isinstance(bundle, dict) else None
    if model is None or not hasattr(model, "predict_proba"):
        raise RuntimeError("The saved model does not provide calibrated class probabilities.")
    probabilities = model.predict_proba(pd.DataFrame([row], columns=feature_columns))[0]
    classes = list(model.classes_)
    if 1 not in classes:
        raise RuntimeError("The saved model has no flooded class.")
    return {
        "model_name": metadata.get("model_name"),
        "susceptibility_probability": float(probabilities[classes.index(1)]),
        "input_features": row,
        "missing_features_imputed_by_model": missing,
        "validation": metadata.get("validation"),
        "trained_at": metadata.get("trained_at"),
        "qualification": (
            "Research-only model susceptibility output, not a forecast, warning, or confirmed flood observation."
        ),
    }
