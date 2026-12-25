from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
import os
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

from flood_detection import (
    BACKEND_DIR,
    STUDY_BOUNDS,
    STUDY_ID,
    get_study_config,
    scene_timestamp,
    FloodDetectionError,
    _fetch_catalog_items,
    _pair_group_key,
    get_flood_study,
)


ASF_RASTER_HOSTS = {"datapool.asf.alaska.edu", "cumulus.asf.alaska.edu"}
ANALYSIS_VERSION = "pooled-otsu-vh-median3-v2"
MAX_RASTER_BYTES = 100 * 1024 * 1024
AOI_GEOMETRY = {
    "type": "Polygon",
    "coordinates": [
        [
            [STUDY_BOUNDS["west"], STUDY_BOUNDS["south"]],
            [STUDY_BOUNDS["east"], STUDY_BOUNDS["south"]],
            [STUDY_BOUNDS["east"], STUDY_BOUNDS["north"]],
            [STUDY_BOUNDS["west"], STUDY_BOUNDS["north"]],
            [STUDY_BOUNDS["west"], STUDY_BOUNDS["south"]],
        ]
    ],
}


def otsu_threshold(values: Any, bins: int = 512) -> float:
    import numpy as np

    sample = np.asarray(values, dtype=np.float64)
    sample = sample[np.isfinite(sample)]
    if sample.size < 2:
        raise FloodDetectionError(422, "Not enough valid radar pixels for threshold analysis.")
    if float(sample.min()) == float(sample.max()):
        raise FloodDetectionError(422, "Radar pixels have no usable backscatter variation.")

    histogram, edges = np.histogram(sample, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    counts = histogram.astype(np.float64)
    cumulative_count = np.cumsum(counts)
    cumulative_sum = np.cumsum(counts * centers)
    total_sum = cumulative_sum[-1]
    denominator = cumulative_count * (sample.size - cumulative_count)
    valid_splits = denominator > 0
    variance = np.full(counts.shape, -np.inf, dtype=np.float64)
    variance[valid_splits] = (
        total_sum * cumulative_count[valid_splits] - cumulative_sum[valid_splits] * sample.size
    ) ** 2 / denominator[valid_splits]
    return float(centers[int(np.argmax(variance))])


def classify_land_to_water_change(
    before_db: Any,
    after_db: Any,
    common_valid: Any,
    threshold_db: float,
) -> Any:
    import numpy as np

    before = np.asarray(before_db)
    after = np.asarray(after_db)
    valid = np.asarray(common_valid, dtype=bool)
    return valid & (before > threshold_db) & (after <= threshold_db)


def _cache_key(before_id: str, after_id: str, study_id: str = STUDY_ID) -> str:
    config = get_study_config(study_id)
    value = f"{ANALYSIS_VERSION}\0{before_id}\0{after_id}"
    if study_id != STUDY_ID:
        value = f"{value}\0regional-v1\0{study_id}\0{json.dumps(config['bounds'], sort_keys=True)}"
    value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _cache_paths(before_id: str, after_id: str, study_id: str = STUDY_ID) -> tuple[Path, Path, Path]:
    directory = BACKEND_DIR / ".cache" / "flood_detection"
    key = _cache_key(before_id, after_id, study_id)
    return (
        directory / "rasters",
        directory / "analysis" / f"{key}.json",
        directory / "analysis" / f"{key}.geojson",
    )


def _validate_pair(
    before_id: str,
    after_id: str,
    study: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    scenes = {scene["id"]: scene for scene in study.get("acquisitions", [])}
    before = scenes.get(before_id)
    after = scenes.get(after_id)
    if before is None or after is None:
        raise FloodDetectionError(400, "Select acquisitions from the requested study's scene list.")
    if study.get("comparison_mode") == "recent_comparison":
        first, last = scene_timestamp(before), scene_timestamp(after)
        if first is None or last is None or first >= last:
            raise FloodDetectionError(400, "The earlier acquisition must precede the later acquisition.")
        if "VH" not in before["polarizations"] or "VH" not in after["polarizations"]:
            raise FloodDetectionError(400, "Both acquisitions must provide VH radar data.")
    else:
        if before["acquisition_date"] >= study["event_date"]:
            raise FloodDetectionError(400, "The selected before-event acquisition is not before the event.")
        if after["acquisition_date"] <= study["event_date"]:
            raise FloodDetectionError(400, "The selected after-event acquisition is not after the event.")
    if _pair_group_key(before) != _pair_group_key(after):
        raise FloodDetectionError(400, "The selected acquisitions do not share a comparable Sentinel-1 orbit and tile.")
    return before, after


def _catalog_asset(items: list[dict[str, Any]], product_id: str) -> tuple[str, str]:
    record = next(
        (
            item
            for item in items
            if (item.get("productName") or item.get("fileName")) == product_id
        ),
        None,
    )
    if record is None:
        raise FloodDetectionError(502, "ASF no longer lists one of the selected RTC products.")
    url = record.get("downloadUrl")
    if not isinstance(url, str):
        raise FloodDetectionError(502, "ASF did not provide a VH raster asset for the selected product.")
    parsed = urllib.parse.urlsplit(url)
    filename = Path(urllib.parse.unquote(parsed.path)).name
    if (
        parsed.scheme != "https"
        or parsed.hostname not in ASF_RASTER_HOSTS
        or parsed.username
        or parsed.password
        or not filename.startswith(f"{product_id}_")
        or not filename.endswith("_VH.tif")
    ):
        raise FloodDetectionError(502, "ASF returned an unsupported Sentinel-1 raster asset.")
    return url, filename


def _download_raster(session: Any, url: str, path: Path) -> Path:
    if path.is_file() and path.stat().st_size > 0:
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + f".{uuid.uuid4().hex}.part")
    response = None
    try:
        response = session.get(
            url,
            headers={"User-Agent": "FloodGuardAI/1.0"},
            stream=True,
            timeout=(20, 180),
            allow_redirects=True,
        )
        if response.status_code in (401, 403):
            body = next(response.iter_content(chunk_size=8192), b"").lower()
            if response.status_code == 401:
                message = "ASF rejected the Earthdata token (HTTP 401). Verify the token is current."
            elif b"eula acceptance failure" in body:
                message = "NASA reports an ASF EULA acceptance failure for the selected raster."
            else:
                message = "ASF denied raster access (HTTP 403). Verify ASF application authorization and data-use terms."
            raise FloodDetectionError(response.status_code, message)
        if response.status_code != 200:
            raise FloodDetectionError(
                502, f"ASF raster download returned HTTP {response.status_code}."
            )

        expected_size = int(response.headers.get("Content-Length", "0") or 0)
        if expected_size > MAX_RASTER_BYTES:
            raise FloodDetectionError(413, "The selected ASF raster exceeds the 100 MB download limit.")
        total_size = 0
        with temporary_path.open("wb") as stream:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                total_size += len(chunk)
                if total_size > MAX_RASTER_BYTES:
                    raise FloodDetectionError(413, "The selected ASF raster exceeds the 100 MB download limit.")
                stream.write(chunk)
        if expected_size and total_size != expected_size:
            raise FloodDetectionError(502, "The ASF raster download was incomplete.")
        os.replace(temporary_path, path)
        return path
    except FloodDetectionError:
        if temporary_path.exists():
            temporary_path.unlink()
        raise
    except Exception as error:
        if temporary_path.exists():
            temporary_path.unlink()
        logging.warning("ASF RTC raster download failed (%s).", type(error).__name__)
        raise FloodDetectionError(502, "Could not retrieve the authenticated ASF RTC raster.") from error
    finally:
        if response is not None:
            response.close()


def _optional_dependencies() -> tuple[Any, ...]:
    try:
        import asf_search
        import numpy as np
        import rasterio
        from rasterio.features import geometry_mask, shapes
        from rasterio.warp import transform_bounds, transform_geom
        from rasterio.windows import Window, from_bounds, transform as window_transform
        from scipy.ndimage import median_filter
    except ImportError as error:
        raise FloodDetectionError(
            503,
            "Install the optional SAR dependencies from backend/requirements-sar.txt to run raster analysis.",
        ) from error
    return (
        asf_search,
        np,
        rasterio,
        geometry_mask,
        shapes,
        window_transform,
        transform_bounds,
        transform_geom,
        Window,
        from_bounds,
        median_filter,
    )


def _read_scene(
    path: Path,
    expected_scene: dict[str, Any],
    dependencies: tuple[Any, ...],
    bounds: dict[str, float] | None = None,
) -> dict[str, Any]:
    bounds = bounds or STUDY_BOUNDS
    w, s, e, n = (bounds[k] for k in ("west", "south", "east", "north"))
    aoi_geometry = {"type": "Polygon", "coordinates": [[[w,s],[e,s],[e,n],[w,n],[w,s]]]}
    (
        _,
        np,
        rasterio,
        geometry_mask,
        _,
        window_transform,
        transform_bounds,
        transform_geom,
        Window,
        from_bounds,
        median_filter,
    ) = dependencies

    with rasterio.open(path) as dataset:
        tags = dataset.tags()
        if (
            dataset.driver != "GTiff"
            or dataset.count != 1
            or tags.get("PRODUCT_TYPE") != "RTC-S1"
            or "gamma0" not in tags.get("PROCESSING_INFORMATION_OUTPUT_BACKSCATTER_NORMALIZATION_CONVENTION", "").lower()
            or tags.get("PROCESSING_INFORMATION_OUTPUT_BACKSCATTER_EXPRESSION_CONVENTION") != "linear backscatter intensity"
            or tags.get("PROCESSING_INFORMATION_RADIOMETRIC_TERRAIN_CORRECTION_APPLIED") != "True"
            or "VH" not in tags.get("LAYER_NAME", "")
        ):
            raise FloodDetectionError(422, "The downloaded asset is not a validated OPERA RTC-S1 VH gamma0 GeoTIFF.")
        if str(tags.get("TRACK_NUMBER")) != str(expected_scene["relative_orbit"]):
            raise FloodDetectionError(422, "The raster track metadata does not match the ASF acquisition catalog.")
        expected_burst = expected_scene["tile"].replace("-", "_").lower()
        if tags.get("BURST_ID", "").lower() != expected_burst:
            raise FloodDetectionError(422, "The raster burst metadata does not match the selected acquisition.")
        if not dataset.crs:
            raise FloodDetectionError(422, "The ASF RTC raster has no coordinate reference system.")
        crs = dataset.crs
        if not crs.is_projected:
            raise FloodDetectionError(422, "A projected metric CRS is required for raster area calculation.")
        unit_name, unit_factor = crs.linear_units_factor
        unit_name = unit_name.lower()
        unit_factor = float(unit_factor)
        if unit_name not in {"metre", "meter"}:
            raise FloodDetectionError(422, "The raster CRS must use meter-based coordinates.")
        if len(dataset.res) != 2 or not math.isclose(abs(dataset.res[0]), abs(dataset.res[1]), rel_tol=0.0, abs_tol=0.01):
            raise FloodDetectionError(422, "The raster pixel dimensions are not square and cannot be safely compared.")

        projected_bounds = transform_bounds(
            "EPSG:4326",
            dataset.crs,
            bounds["west"],
            bounds["south"],
            bounds["east"],
            bounds["north"],
            densify_pts=21,
        )
        full_window = from_bounds(*projected_bounds, transform=dataset.transform)
        full_window = full_window.round_offsets().round_lengths()
        full_height = int(full_window.height)
        full_width = int(full_window.width)
        if full_height <= 0 or full_width <= 0 or full_height * full_width > 10_000_000:
            raise FloodDetectionError(422, "The requested study raster is empty or exceeds the processing limit.")
        try:
            image_window = full_window.intersection(Window(0, 0, dataset.width, dataset.height))
        except rasterio.errors.WindowError as error:
            raise FloodDetectionError(422, "The selected acquisition does not overlap this study area.") from error
        row_offset = int(image_window.row_off - full_window.row_off)
        column_offset = int(image_window.col_off - full_window.col_off)

        values = np.full((full_height, full_width), np.nan, dtype=np.float32)
        raster_values = dataset.read(1, window=image_window, masked=True)
        clipped = raster_values.filled(np.nan).astype(np.float32)
        values[
            row_offset : row_offset + clipped.shape[0],
            column_offset : column_offset + clipped.shape[1],
        ] = clipped

        full_transform = window_transform(full_window, dataset.transform)
        projected_aoi = transform_geom("EPSG:4326", dataset.crs, aoi_geometry)
        inside_aoi = geometry_mask(
            [projected_aoi],
            out_shape=values.shape,
            transform=full_transform,
            invert=True,
            all_touched=False,
        )
        valid = inside_aoi & np.isfinite(values) & (values > 0)
        if not valid.any():
            raise FloodDetectionError(422, "The selected acquisition has no valid VH pixels in the requested study area.")

        backscatter_db = np.full(values.shape, np.nan, dtype=np.float32)
        backscatter_db[valid] = 10.0 * np.log10(values[valid])
        fill_value = float(np.median(backscatter_db[valid]))
        filtered_db = median_filter(
            np.where(valid, backscatter_db, fill_value),
            size=3,
            mode="nearest",
        )
        pixel_area_m2 = abs(
            dataset.transform.a * dataset.transform.e
            - dataset.transform.b * dataset.transform.d
        ) * unit_factor**2
        if not math.isfinite(pixel_area_m2) or pixel_area_m2 <= 0:
            raise FloodDetectionError(422, "The raster pixel area is invalid.")

        return {
            "backscatter_db": filtered_db,
            "valid": valid,
            "inside_aoi": inside_aoi,
            "crs": dataset.crs,
            "transform": full_transform,
            "grid": {
                "crs": str(dataset.crs),
                "transform": tuple(dataset.transform),
                "window": (
                    full_window.row_off,
                    full_window.col_off,
                    full_window.height,
                    full_window.width,
                ),
            },
            "pixel_area_m2": pixel_area_m2,
            "resolution_m": [abs(float(value) * unit_factor) for value in dataset.res],
            "tags": tags,
        }


def _build_geojson(
    candidate_mask: Any,
    analysis_id: str,
    source_crs: Any,
    transform: Any,
    dependencies: tuple[Any, ...],
) -> dict[str, Any]:
    _, np, _, _, shapes, _, _, transform_geom, _, _, _ = dependencies
    polygons = []
    for geometry, value in shapes(
        candidate_mask.astype(np.uint8),
        mask=candidate_mask,
        transform=transform,
        connectivity=8,
    ):
        if value != 1:
            continue
        polygons.append(geometry["coordinates"])
    features = []
    if polygons:
        multipolygon = transform_geom(
            source_crs,
            "EPSG:4326",
            {"type": "MultiPolygon", "coordinates": polygons},
            precision=6,
        )
        features.append(
            {
                "type": "Feature",
                "geometry": multipolygon,
                "properties": {
                    "analysis_id": analysis_id,
                    "classification": "potential_land_to_low_backscatter_change",
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "name": "Experimental Sentinel-1 low-backscatter change candidates",
        "features": features,
    }


def _cached_analysis(json_path: Path, geojson_path: Path) -> dict[str, Any] | None:
    if not json_path.is_file() or not geojson_path.is_file():
        return None
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def get_flood_analysis(
    before_id: str,
    after_id: str,
    refresh: bool = False,
    study_id: str = STUDY_ID,
) -> dict[str, Any]:
    config = get_study_config(study_id)
    if not isinstance(before_id, str) or not isinstance(after_id, str):
        raise FloodDetectionError(400, "Both Sentinel-1 acquisition IDs are required.")
    raster_dir, json_path, geojson_path = _cache_paths(before_id, after_id, study_id)
    if not refresh:
        cached = _cached_analysis(json_path, geojson_path)
        if (
            cached is not None and cached.get("study_id", STUDY_ID) == study_id
            and cached.get("before", {}).get("product_id") == before_id
            and cached.get("after", {}).get("product_id") == after_id
            and (study_id == STUDY_ID or cached.get("study_area", {}).get("bounds") == config["bounds"])
        ):
            # Keep pre-upgrade Chennai cached results readable, with explicit identity.
            return {**cached, "study_id": study_id, "city": config["city"],
                    "comparison_mode": config["mode"], "study_area": {"name": config["name"],
                    "bounds": config["bounds"], "center": config["center"]}}

    study = get_flood_study(study_id=study_id)
    if study.get("study_id") != study_id or study["study_area"]["bounds"] != config["bounds"]:
        raise FloodDetectionError(422, "The catalogue does not match the requested study area.")
    before_scene, after_scene = _validate_pair(before_id, after_id, study)
    token = os.environ.get("NASA_EARTHDATA_TOKEN", "").strip()
    if not token:
        raise FloodDetectionError(
            503,
            "Set NASA_EARTHDATA_TOKEN in backend/.env to retrieve authenticated ASF RTC rasters.",
        )

    dependencies = _optional_dependencies()
    asf_search = dependencies[0]
    try:
        items = _fetch_catalog_items() if study_id == STUDY_ID else _fetch_catalog_items(study_id, config=config)
    except FloodDetectionError:
        raise
    before_url, before_filename = _catalog_asset(items, before_id)
    after_url, after_filename = _catalog_asset(items, after_id)
    session = asf_search.ASFSession().auth_with_token(token)
    try:
        before_path = _download_raster(session, before_url, raster_dir / before_filename)
        after_path = _download_raster(session, after_url, raster_dir / after_filename)
    finally:
        session.close()

    before = _read_scene(before_path, before_scene, dependencies, config["bounds"])
    after = _read_scene(after_path, after_scene, dependencies, config["bounds"])
    if (
        before["grid"] != after["grid"]
        or before["backscatter_db"].shape != after["backscatter_db"].shape
        or not math.isclose(before["pixel_area_m2"], after["pixel_area_m2"], rel_tol=0.0, abs_tol=0.01)
    ):
        raise FloodDetectionError(422, "The selected RTC rasters do not share an aligned grid and pixel scale.")

    np = dependencies[1]
    common_valid = before["valid"] & after["valid"]
    valid_pixel_count = int(common_valid.sum())
    study_pixel_count = int(before["inside_aoi"].sum())
    if valid_pixel_count < 2 or study_pixel_count == 0:
        raise FloodDetectionError(422, "There are not enough overlapping valid pixels for comparison.")
    pooled_values = np.concatenate(
        [
            before["backscatter_db"][common_valid],
            after["backscatter_db"][common_valid],
        ]
    )
    threshold_db = otsu_threshold(pooled_values)
    candidate_mask = classify_land_to_water_change(
        before["backscatter_db"],
        after["backscatter_db"],
        common_valid,
        threshold_db,
    )
    candidate_pixel_count = int(candidate_mask.sum())
    pixel_area_m2 = before["pixel_area_m2"]
    candidate_area_m2 = candidate_pixel_count * pixel_area_m2
    analysis_id = _cache_key(before_id, after_id, study_id)
    geojson = _build_geojson(
        candidate_mask,
        analysis_id,
        before["crs"],
        before["transform"],
        dependencies,
    )

    for feature in geojson["features"]:
        feature["properties"].update(study_id=study_id, city=config["city"],
                                     comparison_mode=config["mode"])
    rasterio = dependencies[2]
    transform_bounds = dependencies[6]
    window_height, window_width = candidate_mask.shape
    left, bottom, right, top = rasterio.transform.array_bounds(
        window_height,
        window_width,
        before["transform"],
    )
    geographic_bounds = transform_bounds(
        before["crs"],
        "EPSG:4326",
        left,
        bottom,
        right,
        top,
        densify_pts=21,
    )
    retrieval_timestamp = dt.datetime.fromtimestamp(
        max(before_path.stat().st_mtime, after_path.stat().st_mtime),
        tz=dt.timezone.utc,
    )
    processing_timestamp = dt.datetime.now(dt.timezone.utc)
    analysis = {
        "status": "complete",
        "study_id": study_id,
        "city": config["city"],
        "comparison_mode": config["mode"],
        "study_area": study["study_area"],
        "result_type": "experimental_land_to_low_backscatter_candidates",
        "label": "Experimental radar change candidates - not a validated flood extent",
        "method": (
            "3x3 median-filtered VH gamma0 backscatter converted to dB; "
            "one pooled Otsu threshold; pixels changing from above to at/below that threshold."
        ),
        "before": {
            "product_id": before_id,
            "acquired_at": before_scene["acquired_at"],
            "processing_at": before["tags"].get("PROCESSING_DATETIME"),
        },
        "after": {
            "product_id": after_id,
            "acquired_at": after_scene["acquired_at"],
            "processing_at": after["tags"].get("PROCESSING_DATETIME"),
        },
        "retrieved_at": retrieval_timestamp.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "processed_at": processing_timestamp.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "product_name": "NASA OPERA Level-2 Radiometric Terrain Corrected Sentinel-1 (RTC-S1)",
        "data_source": "NASA OPERA / Alaska Satellite Facility DAAC",
        "polarization": "VH",
        "backscatter_convention": "linear gamma0 normalized backscatter; converted to dB for classification",
        "spatial_resolution_m": before["resolution_m"],
        "crs": before["grid"]["crs"],
        "pixel_area_m2": round(pixel_area_m2, 4),
        "threshold_db": round(threshold_db, 4),
        "candidate_pixel_count": candidate_pixel_count,
        "candidate_area_hectares": round(candidate_area_m2 / 10000.0, 4),
        "candidate_area_square_kilometres": round(candidate_area_m2 / 1000000.0, 6),
        "study_area_pixel_count": study_pixel_count,
        "valid_overlap_pixel_count": valid_pixel_count,
        "valid_coverage_fraction": round(valid_pixel_count / study_pixel_count, 6),
        "missing_or_unobserved_pixel_count": study_pixel_count - valid_pixel_count,
        "connected_candidate_polygons": (
            0 if not geojson["features"] else len(geojson["features"][0]["geometry"]["coordinates"])
        ),
        "extent_geojson_url": "/api/flood-detection/extent.geojson?"
        + urllib.parse.urlencode({"before_id": before_id, "after_id": after_id, "study_id": study_id}),
        "extent_bounds": [
            [geographic_bounds[1], geographic_bounds[0]],
            [geographic_bounds[3], geographic_bounds[2]],
        ],
        "mask_notes": {
            "missing_data": "Only pixels valid in both acquisitions and inside the study-area polygon are classified.",
            "permanent_water": "Stable low-backscatter pixels in both dates are excluded by the change condition; no independent permanent-water reference mask was applied.",
            "terrain": "The input RTC product is terrain corrected. No separate slope or layover/shadow mask was retrieved; no-data and common-valid masks are applied.",
            "speckle": "A 3×3 median filter is applied to each acquisition before thresholding.",
        },
        "qualification": (
            "Recent chronological radar change candidates in the selected reference-point box. "
            "No verified flood event or onset date is assigned. Not a confirmed flood map or alert."
            if config["mode"] == "recent_comparison" else
            f"The after pass is {after_scene['acquisition_date']} and is "
            f"{(dt.date.fromisoformat(after_scene['acquisition_date']) - dt.date.fromisoformat(study['event_date'])).days} "
            "days after the reported event date. This is a backscatter-change candidate map, "
            "not a confirmed flood footprint or a measure of peak event inundation."
        ),
        "attribution": "NASA OPERA RTC-S1 / ASF DAAC; Sentinel-1 VH",
    }

    json_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_json(geojson_path, geojson)
    _atomic_json(json_path, analysis)
    return analysis


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + f".{uuid.uuid4().hex}.part")
    try:
        temporary.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def get_flood_extent_geojson_path(before_id: str, after_id: str, study_id: str = STUDY_ID) -> Path:
    _, json_path, geojson_path = _cache_paths(before_id, after_id, study_id)
    config = get_study_config(study_id)
    payload = _cached_analysis(json_path, geojson_path)
    if (
        payload is None or payload.get("study_id", STUDY_ID) != study_id
        or payload.get("before", {}).get("product_id") != before_id
        or payload.get("after", {}).get("product_id") != after_id
        or (study_id != STUDY_ID and payload.get("study_area", {}).get("bounds") != config["bounds"])
    ):
        raise FloodDetectionError(404, "Run the requested study analysis before requesting its extent overlay.")
    return geojson_path
