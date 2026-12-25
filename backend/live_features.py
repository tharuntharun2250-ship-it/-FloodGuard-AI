import argparse
import json
import math
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import ee

from verify_live_terrain import (
    build_terrain,
    sample_locations
)

TRAINING_VERSION = "07B"
MAX_AGE_HOURS = 12


def parse_time(value):
    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def get_live_features(project, latitude, longitude, name):

    query = urlencode({
        "lat": latitude,
        "lon": longitude,
        "name": name
    })

    port_file = (
        Path(__file__).resolve().parent
        / ".cache/local_backend_port.json"
    )

    if not port_file.is_file():
        raise RuntimeError("Start backend/run_local.py first.")

    port = int(json.loads(
        port_file.read_text(encoding="utf-8")
    )["port"])

    url = (
        f"http://127.0.0.1:{port}"
        "/api/analytics/rainfall?" + query
    )

    print("Retrieving NASA rainfall...")

    with urlopen(url, timeout=240) as response:
        rainfall = json.load(response)

    return assemble_live_features(
        project, latitude, longitude, name, rainfall
    )


def assemble_live_features(
    project, latitude, longitude, name, rainfall
):
    location = rainfall["location"]

    if (
        not math.isclose(
            float(location["latitude"]),
            latitude,
            abs_tol=1e-6
        )
        or not math.isclose(
            float(location["longitude"]),
            longitude,
            abs_tol=1e-6
        )
    ):
        raise RuntimeError("Rainfall location mismatch.")

    product = rainfall["product"]

    if product["collection"] != "GPM_3IMERGHHE":
        raise RuntimeError("Unexpected rainfall collection.")

    if product["historical_selection"]:
        raise RuntimeError("Expected current rainfall.")

    end = parse_time(rainfall["analysis_window_end_utc"])

    features = {}

    for hours in (24, 72):
        record = rainfall["accumulations"][f"{hours}h"]["imerg"]

        expected = hours * 2

        if (
            not record["complete"]
            or record["available_intervals"] != expected
            or record["expected_intervals"] != expected
            or parse_time(record["window_end_utc"]) != end
            or parse_time(record["window_start_utc"])
               != end - timedelta(hours=hours)
        ):
            raise RuntimeError(
                f"Incomplete {hours}-hour rainfall coverage."
            )

        features[f"rainfall_{hours}h_mm"] = float(
            record["value_mm"]
        )

    print("Rainfall coverage verified.")
    print("Connecting to Earth Engine...")

    ee.Initialize(project=project)

    image, projection = build_terrain()

    print("Retrieving terrain features...")

    terrain = sample_locations(
        image,
        projection,
        [{
            "sample_id": 0,
            "latitude": latitude,
            "longitude": longitude
        }]
    ).get(0)

    if terrain is None:
        raise RuntimeError("Terrain features unavailable.")

    for name_key in (
        "elevation_m",
        "slope_degrees",
        "drainage_density"
    ):
        features[name_key] = float(terrain[name_key])

    if not all(
        math.isfinite(value)
        for value in features.values()
    ):
        raise RuntimeError("Invalid feature values.")

    if not (
        0 <= features["rainfall_24h_mm"]
        <= features["rainfall_72h_mm"]
        and 0 <= features["slope_degrees"] <= 90
        and features["drainage_density"] >= 0
    ):
        raise RuntimeError("Feature consistency check failed.")

    age = (
        datetime.now(timezone.utc) - end
    ).total_seconds() / 3600

    fresh = 0 <= age <= MAX_AGE_HOURS

    current_version = str(
        product["version"]
    ).upper().removeprefix("V")

    version_match = (
        current_version == TRAINING_VERSION
    )

    return {
        "location": rainfall["location"],
        "features": features,
        "features_available": True,
        "rainfall_coverage_percent": 100,
        "rainfall_window_end_utc": end.isoformat(),
        "rainfall_age_hours": round(age, 2),
        "freshness_check_passed": fresh,
        "training_product_version": TRAINING_VERSION,
        "current_product_version": current_version,
        "reported_version_matches": version_match,
        "status": (
            "research_review_required"
            if version_match
            else "product_version_review_required"
        ),
        "retrieved_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "predictions_enabled": False
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--lat", type=float, default=13.08)
    parser.add_argument("--lon", type=float, default=80.27)
    parser.add_argument("--name", default="Chennai")

    args = parser.parse_args()

    result = get_live_features(
        args.project,
        args.lat,
        args.lon,
        args.name
    )

    output = Path(__file__).resolve().parent / ".cache"
    output.mkdir(exist_ok=True)

    file = output / "live_feature_snapshot.json"

    file.write_text(
        json.dumps(result, indent=2, allow_nan=False),
        encoding="utf-8"
    )

    print("\n" + "=" * 55)
    print("FLOODGUARD AI - LIVE FEATURE SNAPSHOT")
    print("=" * 55)
    print(json.dumps(result, indent=2, allow_nan=False))
    print("\nSaved:", file)
    print("FEATURE EXTRACTION COMPLETED")


if __name__ == "__main__":
    main()
