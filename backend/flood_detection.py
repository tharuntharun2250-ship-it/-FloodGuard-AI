from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


BACKEND_DIR = Path(__file__).resolve().parent
ASF_SEARCH_URL = "https://api.daac.asf.alaska.edu/services/search/param"
ASF_BROWSE_HOST = "datapool.asf.alaska.edu"
STUDY_ID = "michaung-chennai"
STUDY_EVENT_DATE = dt.date(2023, 12, 5)
STUDY_REFERENCE_POINT = {"latitude": 13.08784, "longitude": 80.27847}
CATALOG_CACHE_KEY = "michaung-chennai-v2"
STUDY_BOUNDS = {
    "south": 12.7,
    "west": 80.0,
    "north": 13.3,
    "east": 80.6,
}
STUDY_WKT = (
    "POLYGON ((80 12.7, 80.6 12.7, 80.6 13.3, "
    "80 13.3, 80 12.7))"
)
CATALOG_START = "2023-10-01"
CATALOG_END = "2024-02-15"
CATALOG_CACHE_TTL = 6 * 60 * 60
_cache_lock = threading.Lock()


class FloodDetectionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _cache_connection() -> sqlite3.Connection:
    cache_dir = BACKEND_DIR / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(cache_dir / "flood_detection.sqlite3", timeout=10)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS catalog_cache "
        "(cache_key TEXT PRIMARY KEY, expires_at REAL NOT NULL, value TEXT NOT NULL)"
    )
    return connection


def _cache_get(cache_key: str = CATALOG_CACHE_KEY) -> dict[str, Any] | None:
    with _cache_lock:
        with closing(_cache_connection()) as connection:
            with connection:
                row = connection.execute(
                    "SELECT expires_at, value FROM catalog_cache WHERE cache_key = ?",
                    (cache_key,),
                ).fetchone()
                if not row:
                    return None
                expires_at, value = row
                if expires_at <= time.time():
                    connection.execute(
                        "DELETE FROM catalog_cache WHERE cache_key = ?",
                        (cache_key,),
                    )
                    return None
                return json.loads(value)


def _cache_set(value: dict[str, Any], cache_key: str = CATALOG_CACHE_KEY) -> None:
    encoded = json.dumps(value, separators=(",", ":"), allow_nan=False)
    with _cache_lock:
        with closing(_cache_connection()) as connection:
            with connection:
                connection.execute(
                    "INSERT OR REPLACE INTO catalog_cache(cache_key, expires_at, value) "
                    "VALUES (?, ?, ?)",
                    (cache_key, time.time() + CATALOG_CACHE_TTL, encoded),
                )


def normalize_asf_catalog(payload: Any) -> list[dict[str, Any]]:
    while (
        isinstance(payload, list)
        and len(payload) == 1
        and isinstance(payload[0], list)
    ):
        payload = payload[0]
    if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
        raise FloodDetectionError(502, "ASF returned an unsupported acquisition catalog response.")
    return payload


def _trusted_browse_url(values: Any) -> str | None:
    urls = values if isinstance(values, list) else [values]
    candidates = []
    for value in urls:
        if not isinstance(value, str):
            continue
        parsed = urlsplit(value)
        if (
            parsed.scheme == "https"
            and parsed.hostname == ASF_BROWSE_HOST
            and parsed.path.startswith("/BROWSE/OPERA-S1/")
            and parsed.path.lower().endswith(".png")
        ):
            candidates.append(value)
    return next(
        (
            value
            for value in candidates
            if value.lower().endswith("_browse_thumbnail.png")
        ),
        next(
            (value for value in candidates if value.lower().endswith("_browse.png")),
            None,
        ),
    )


def parse_asf_footprint(value: Any) -> list[list[float]] | None:
    if not isinstance(value, str) or not value.lstrip().upper().startswith("POLYGON"):
        return None
    coordinates = [
        [float(latitude), float(longitude)]
        for longitude, latitude in re.findall(
            r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", value
        )
    ]
    return coordinates if len(coordinates) >= 4 else None


def footprint_contains_point(
    footprint_latlon: list[list[float]] | None,
    latitude: float,
    longitude: float,
) -> bool:
    if not footprint_latlon:
        return False
    inside = False
    for index, (lat1, lon1) in enumerate(footprint_latlon):
        lat2, lon2 = footprint_latlon[(index + 1) % len(footprint_latlon)]
        if (lat1 > latitude) != (lat2 > latitude):
            crossing_lon = (lon2 - lon1) * (latitude - lat1) / (lat2 - lat1) + lon1
            if longitude < crossing_lon:
                inside = not inside
    return inside


def parse_asf_acquisition(item: dict[str, Any]) -> dict[str, Any] | None:
    product_id = item.get("productName") or item.get("fileName")
    acquired_at = item.get("startTime")
    if not isinstance(product_id, str) or not isinstance(acquired_at, str):
        return None
    try:
        parsed_time = dt.datetime.fromisoformat(acquired_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    tile_match = re.search(r"_(T\d{3}-\d{6}-IW\d)_", product_id)
    if not tile_match:
        return None
    polarizations = item.get("polarization")
    if not isinstance(polarizations, list):
        polarizations = []
    return {
        "id": product_id,
        "acquired_at": acquired_at,
        "acquisition_date": parsed_time.date().isoformat(),
        "platform": item.get("platform"),
        "orbit_direction": item.get("flightDirection"),
        "relative_orbit": item.get("track"),
        "tile": tile_match.group(1),
        "subswath": item.get("subswath"),
        "polarizations": [value for value in polarizations if isinstance(value, str)],
        "processing_date": item.get("processingDate"),
        "product_version": item.get("pgeVersion"),
        "processing_level": item.get("processingLevel"),
        "browse_url": _trusted_browse_url(item.get("browse")),
        "footprint_latlon": parse_asf_footprint(item.get("stringFootprint")),
    }


def _pair_group_key(scene: dict[str, Any]) -> tuple[Any, ...]:
    return (
        scene["platform"],
        scene["orbit_direction"],
        str(scene["relative_orbit"]),
        scene["tile"],
        scene["subswath"],
        tuple(sorted(scene["polarizations"])),
    )


def build_study_payload(items: list[dict[str, Any]]) -> dict[str, Any]:
    scenes = [
        scene
        for item in items
        if (scene := parse_asf_acquisition(item)) is not None
    ]
    scenes.sort(key=lambda scene: scene["acquired_at"])
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for scene in scenes:
        if not footprint_contains_point(
            scene["footprint_latlon"],
            STUDY_REFERENCE_POINT["latitude"],
            STUDY_REFERENCE_POINT["longitude"],
        ):
            continue
        groups.setdefault(_pair_group_key(scene), []).append(scene)

    candidates = []
    for group in groups.values():
        before = [
            scene
            for scene in group
            if dt.date.fromisoformat(scene["acquisition_date"]) < STUDY_EVENT_DATE
        ]
        after = [
            scene
            for scene in group
            if dt.date.fromisoformat(scene["acquisition_date"]) > STUDY_EVENT_DATE
        ]
        if before and after:
            selected_before = max(before, key=lambda scene: scene["acquired_at"])
            selected_after = min(after, key=lambda scene: scene["acquired_at"])
            candidates.append((selected_before, selected_after, group))

    selected_pair = min(
        candidates,
        key=lambda pair: (
            dt.date.fromisoformat(pair[1]["acquisition_date"]) - STUDY_EVENT_DATE,
            STUDY_EVENT_DATE - dt.date.fromisoformat(pair[0]["acquisition_date"]),
        ),
        default=None,
    )
    if selected_pair:
        before, after, selected_group = selected_pair
        acquisitions = selected_group
        days_after_event = (
            dt.date.fromisoformat(after["acquisition_date"]) - STUDY_EVENT_DATE
        ).days
        pair = {
            "before_id": before["id"],
            "after_id": after["id"],
            "days_after_event": days_after_event,
            "temporal_gap_days": (
                dt.date.fromisoformat(after["acquisition_date"])
                - dt.date.fromisoformat(before["acquisition_date"])
            ).days,
        }
    else:
        acquisitions = []
        pair = None

    return {
        "study_id": STUDY_ID,
        "study_name": "Cyclone Michaung · Chennai",
        "event_date": STUDY_EVENT_DATE.isoformat(),
        "study_area": {
            "name": "Chennai study area",
            "bounds": STUDY_BOUNDS,
            "center": STUDY_REFERENCE_POINT,
        },
        "source": {
            "name": "NASA OPERA Sentinel-1 RTC-S1 via ASF DAAC",
            "catalog_url": ASF_SEARCH_URL,
            "attribution": "NASA OPERA / Alaska Satellite Facility DAAC",
        },
        "catalog_window": {"start": CATALOG_START, "end": CATALOG_END},
        "catalog_acquisition_count": len(scenes),
        "acquisitions": acquisitions,
        "default_pair": pair,
        "analysis": {
            "status": "not_run",
            "area_hectares": None,
            "area_square_kilometres": None,
            "extent": None,
            "reason": (
                "Authenticated numerical raster analysis has not run yet. "
                "Catalog browse previews are display-only and are not used for classification."
            ),
        },
        "comparison_caveat": (
            f"The selected post-event acquisition is {selected_pair[1]['acquisition_date']} "
            f"({selected_pair[1]['acquired_at']})"
            if selected_pair
            else "No compatible pre/post acquisition pair is currently available."
        ),
    }


def _fetch_catalog_items(study_id: str = STUDY_ID, *, config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    config = config or get_study_config(study_id)
    query = urllib.parse.urlencode(
        {
            "dataset": "OPERA-S1",
            "processingLevel": "RTC",
            "start": config["start"],
            "end": config["end"],
            "intersectsWith": config["wkt"],
            "output": "json",
            "maxResults": "200",
        }
    )
    request = urllib.request.Request(
        f"{ASF_SEARCH_URL}?{query}",
        headers={
            "Accept": "application/json",
            "User-Agent": "FloodGuardAI/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise FloodDetectionError(
            502, f"ASF acquisition catalog returned HTTP {error.code}."
        ) from error
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise FloodDetectionError(
            502, "Could not retrieve the ASF Sentinel-1 acquisition catalog."
        ) from error
    return normalize_asf_catalog(payload)




# Validated reference locations from client/src/data/tamilNaduLocations.js.
# Regional AOIs are reference-point boxes, not city or district boundaries.
REGIONAL_CITIES = {
    "city-chennai": ("Chennai", 13.08784, 80.27847),
    "city-coimbatore": ("Coimbatore", 11.00555, 76.96612),
    "city-cuddalore": ("Cuddalore", 11.75617, 79.76693),
    "city-dharmapuri": ("Dharmapuri", 12.12770, 78.15794),
    "city-erode": ("Erode", 11.34280, 77.72741),
    "city-madurai": ("Madurai", 9.91900, 78.11953),
    "city-thanjavur": ("Thanjavur", 10.78523, 79.13909),
    "city-tiruchirappalli": ("Tiruchirappalli", 10.81550, 78.69651),
    "city-thoothukudi": ("Thoothukudi", 8.76735, 78.13425),
    "city-tirunelveli": ("Tirunelveli", 8.72742, 77.68380),
    "city-vellore": ("Vellore", 12.91840, 79.13255),
    "city-salem": ("Salem", 11.65376, 78.15538),
    "city-kanyakumari": ("Kanyakumari", 8.09008, 77.53841),
}


def get_study_config(study_id: str = STUDY_ID, now: dt.datetime | None = None) -> dict[str, Any]:
    if study_id == STUDY_ID:
        return {
            "id": STUDY_ID, "city": "Chennai", "mode": "historical_event",
            "name": "Cyclone Michaung - Chennai", "event_date": STUDY_EVENT_DATE.isoformat(),
            "center": dict(STUDY_REFERENCE_POINT), "bounds": dict(STUDY_BOUNDS),
            "start": CATALOG_START, "end": CATALOG_END, "wkt": STUDY_WKT,
            "catalog_cache_key": CATALOG_CACHE_KEY,
        }
    if not isinstance(study_id, str) or study_id not in REGIONAL_CITIES:
        raise FloodDetectionError(400, "Unknown flood study location.")
    name, lat, lon = REGIONAL_CITIES[study_id]
    b = {"south": round(lat-.15, 6), "north": round(lat+.15, 6),
         "west": round(lon-.15, 6), "east": round(lon+.15, 6)}
    west, south, east, north = b["west"], b["south"], b["east"], b["north"]
    now = now or dt.datetime.now(dt.timezone.utc)
    start = (now - dt.timedelta(days=90)).date().isoformat()
    # Include the current UTC day's observations; future timestamps are rejected.
    end = now.date().isoformat()
    return {
        "id": study_id, "city": name, "mode": "recent_comparison",
        "name": f"{name} - recent radar comparison", "event_date": None,
        "center": {"latitude": lat, "longitude": lon}, "bounds": b,
        "start": start, "end": end,
        "wkt": f"POLYGON (({west} {south}, {east} {south}, {east} {north}, {west} {north}, {west} {south}))",
        "catalog_cache_key": f"recent-v1:{study_id}:{end}",
    }


def scene_timestamp(scene: dict[str, Any]) -> dt.datetime | None:
    try:
        value = dt.datetime.fromisoformat(scene["acquired_at"].replace("Z", "+00:00"))
        return value.astimezone(dt.timezone.utc) if value.tzinfo else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def build_regional_study(items: list[dict[str, Any]], config: dict[str, Any],
                         now: dt.datetime | None = None) -> dict[str, Any]:
    now = now or dt.datetime.now(dt.timezone.utc)
    groups: dict[tuple[Any, ...], dict[dt.datetime, dict[str, Any]]] = {}
    for item in items:
        scene = parse_asf_acquisition(item)
        if not scene or not all(scene.get(k) for k in ("platform", "orbit_direction", "relative_orbit", "tile")):
            continue
        stamp = scene_timestamp(scene)
        if (stamp is None or stamp > now or stamp.date().isoformat() < config["start"]
                or stamp.date().isoformat() > config["end"] or "VH" not in scene["polarizations"]):
            continue
        if not footprint_contains_point(scene["footprint_latlon"], config["center"]["latitude"], config["center"]["longitude"]):
            continue
        # Deterministic deduplication of repeated/reprocessed acquisition times.
        group = groups.setdefault(_pair_group_key(scene), {})
        old = group.get(stamp)
        if old is None or (str(scene.get("processing_date") or ""), scene["id"]) > (str(old.get("processing_date") or ""), old["id"]):
            group[stamp] = scene
    ordered = [[group[t] for t in sorted(group)] for group in groups.values() if len(group) >= 2]
    selected = max(ordered, key=lambda g: (scene_timestamp(g[-1]), scene_timestamp(g[-2]), g[-1]["id"]), default=[])
    pair = None
    if selected:
        before, after = selected[-2:]
        pair = {
            "before_id": before["id"], "after_id": after["id"],
            "days_after_event": None,
            "temporal_gap_days": (scene_timestamp(after) - scene_timestamp(before)).total_seconds() / 86400,
        }
    return {
        "study_id": config["id"], "study_name": config["name"],
        "city": config["city"], "comparison_mode": config["mode"], "event_date": None,
        "study_area": {"name": f'{config["city"]} reference study area', "bounds": config["bounds"], "center": config["center"]},
        "source": {"name": "NASA OPERA Sentinel-1 RTC-S1 via ASF DAAC", "catalog_url": ASF_SEARCH_URL,
                   "attribution": "NASA OPERA / Alaska Satellite Facility DAAC"},
        "catalog_window": {"start": config["start"], "end": config["end"]},
        "catalog_acquisition_count": len(items), "catalog_limit_reached": len(items) >= 200,
        "acquisitions": selected, "default_pair": pair,
        "analysis": {"status": "not_run", "area_hectares": None, "area_square_kilometres": None, "extent": None,
                     "reason": "Numerical raster retrieval and compatibility checks have not run."},
        "comparison_caveat": (
            "Recent chronological radar comparison, not a confirmed flood event. No flood onset date is assigned."
            if selected else "No compatible pair found in the returned catalogue records."
        ),
    }


def get_flood_study(refresh: bool = False, study_id: str = STUDY_ID) -> dict[str, Any]:
    config = get_study_config(study_id)
    key = config["catalog_cache_key"]
    if not refresh:
        cached = _cache_get(key)
        if isinstance(cached, dict) and cached.get("study_id") == study_id and cached.get("study_area", {}).get("bounds") == config["bounds"]:
            return {**cached, "city": config["city"], "comparison_mode": config["mode"]}
    if study_id == STUDY_ID:
        # Preserve the historical selection algorithm and original cache identity.
        payload = build_study_payload(_fetch_catalog_items())
        payload.update(city="Chennai", comparison_mode="historical_event")
    else:
        payload = build_regional_study(_fetch_catalog_items(study_id, config=config), config)
    _cache_set(payload, key)
    return payload
