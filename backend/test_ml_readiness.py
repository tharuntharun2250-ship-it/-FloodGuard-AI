import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ml_readiness import get_model_readiness, predict_susceptibility
from train_flood_model import DatasetValidationError, REQUIRED_COLUMNS, load_labeled_rows


class ModelReadinessTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.test_backend = Path(temporary.name)

        directory_patch = patch(
            "ml_readiness.BACKEND_DIR",
            self.test_backend
        )

        directory_patch.start()
        self.addCleanup(directory_patch.stop)

    def test_missing_labels_never_produce_a_prediction(self):
        with patch.dict(os.environ, {}, clear=True):
            status = get_model_readiness()

        self.assertEqual(status["status"], "awaiting_validated_labels")
        self.assertFalse(status["model_available"])
        self.assertFalse(status["predictions_enabled"])
        self.assertIsNone(status["prediction"])

    def test_configured_missing_dataset_is_reported_without_prediction(self):
        with patch.dict(os.environ, {"FLOOD_LABELLED_DATASET": "missing-labels.csv"}, clear=True):
            status = get_model_readiness()

        self.assertEqual(status["status"], "configured_dataset_missing")
        self.assertFalse(status["predictions_enabled"])
        self.assertIsNone(status["prediction"])

    def test_present_dataset_still_requires_independent_review(self):
        with tempfile.TemporaryDirectory() as directory:
            dataset = Path(directory) / "labels.csv"
            dataset.write_text("event_id,label\n", encoding="utf-8")
            with patch.dict(os.environ, {"FLOOD_LABELLED_DATASET": str(dataset)}, clear=True):
                status = get_model_readiness()

        self.assertEqual(status["status"], "dataset_ready_for_review")
        self.assertFalse(status["model_available"])
        self.assertFalse(status["predictions_enabled"])
        self.assertIsNone(status["prediction"])

    def test_training_pipeline_rejects_empty_dataset_without_fabricated_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            dataset = Path(directory) / "labels.csv"
            dataset.write_text(",".join(sorted(REQUIRED_COLUMNS)) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(DatasetValidationError, "At least 20"):
                load_labeled_rows(dataset)

    def test_unreadable_or_incomplete_model_artifact_is_not_ready(self):
        with tempfile.TemporaryDirectory() as directory:
            metadata = Path(directory) / "validation.json"
            metadata.write_text('{"model_file":"missing.joblib"}', encoding="utf-8")
            with patch.dict(os.environ, {"FLOOD_MODEL_DIRECTORY": directory}, clear=True):
                status = get_model_readiness()

        self.assertEqual(status["status"], "model_artifact_unavailable")
        self.assertFalse(status["predictions_enabled"])



    def test_research_report_is_available_but_predictions_disabled(self):
        cache = self.test_backend / ".cache"
        cache.mkdir(parents=True)

        report = {
            "report_type": "offline_research_evaluation",
            "validation": {
                "fixture": {"accuracy": 0.5}
            },
            "model_available": True,
            "predictions_enabled": True
        }

        (cache / "research_evaluation.json").write_text(
            json.dumps(report),
            encoding="utf-8"
        )

        with patch.dict(os.environ, {
            "FLOOD_MODEL_REVIEWED": "true",
            "FLOOD_MODEL_PREDICTIONS_ENABLED": "true"
        }, clear=True):
            status = get_model_readiness()

            self.assertEqual(
                status["status"],
                "research_evaluation_available"
            )

            self.assertTrue(status["evaluation_available"])
            self.assertFalse(status["model_available"])
            self.assertFalse(status["predictions_enabled"])
            self.assertIsNone(status["prediction"])

            with self.assertRaises(RuntimeError):
                predict_susceptibility({})

    def test_invalid_research_report_never_enables_predictions(self):
        cache = self.test_backend / ".cache"
        cache.mkdir(parents=True)

        (cache / "research_evaluation.json").write_text(
            "invalid json",
            encoding="utf-8"
        )

        with patch.dict(os.environ, {}, clear=True):
            status = get_model_readiness()

        self.assertEqual(
            status["status"],
            "evaluation_report_unavailable"
        )
        self.assertFalse(status["predictions_enabled"])
        self.assertIsNone(status["prediction"])


if __name__ == "__main__":
    unittest.main()
