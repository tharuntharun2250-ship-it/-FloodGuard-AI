from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import logging
import math
import mimetypes
import os
import re
import sqlite3
import threading
import time
from http.cookies import CookieError, SimpleCookie
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from flood_detection import FloodDetectionError, get_flood_study
from flood_processing import get_flood_analysis, get_flood_extent_geojson_path
from auth import AuthService
from ml_readiness import get_model_readiness, predict_susceptibility


ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = Path(__file__).resolve().parent
DIST_DIR = ROOT / "client" / "dist"
NASA_COLLECTION = "GPM_3IMERGHHE"
NASA_PROVIDER = "GES_DISC"
NASA_CMR_URL = "https://cmr.earthdata.nasa.gov/search/granules.json"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
REQUEST_TIMEOUT_SECONDS = 35
RATE_INTERVAL_MINUTES = 30
MAX_PARALLEL_OPENDAP = 8
AUTH_COOKIE_NAME = "floodguard_session"
AUTH_COOKIE_MAX_AGE = 60 * 60 * 24
TN_BOUNDS = {"min_lat": 7.8, "max_lat": 13.7, "min_lon": 76.0, "max_lon": 80.6}
_cache_lock = threading.Lock()
_auth_service_lock = threading.Lock()
_auth_service_instance: AuthService | None = None
_schema_cache: dict[str, tuple[str, list[tuple[str, int]]]] = {}
_axis_cache: dict[str, tuple[list[float], list[float]]] = {}
_login_attempts: dict[str, list[float]] = {}
_login_attempts_lock = threading.Lock()
LOGIN_RATE_LIMIT = 5
LOGIN_RATE_WINDOW_SECONDS = 15 * 60
MAX_RECORD_BODY_BYTES = 1024 * 1024
RECORD_KINDS = {"rainfall_analysis", "flood_analysis", "location", "preferences", "report"}


class APIError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _login_retry_after(client_key: str) -> int:
    now = time.monotonic()
    with _login_attempts_lock:
        recent = [
            timestamp
            for timestamp in _login_attempts.get(client_key, [])
            if now - timestamp < LOGIN_RATE_WINDOW_SECONDS
        ]
        if recent:
            _login_attempts[client_key] = recent
        else:
            _login_attempts.pop(client_key, None)
        if len(recent) < LOGIN_RATE_LIMIT:
            return 0
        return max(1, math.ceil(LOGIN_RATE_WINDOW_SECONDS - (now - recent[0])))


def _record_login_failure(client_key: str) -> None:
    now = time.monotonic()
    with _login_attempts_lock:
        if len(_login_attempts) >= 10000 and client_key not in _login_attempts:
            oldest_key = min(
                _login_attempts,
                key=lambda key: _login_attempts[key][-1] if _login_attempts[key] else now,
            )
            _login_attempts.pop(oldest_key, None)
        attempts = [
            timestamp
            for timestamp in _login_attempts.get(client_key, [])
            if now - timestamp < LOGIN_RATE_WINDOW_SECONDS
        ]
        attempts.append(now)
        _login_attempts[client_key] = attempts


def _clear_login_failures(client_key: str) -> None:
    with _login_attempts_lock:
        _login_attempts.pop(client_key, None)


def auth_service() -> AuthService:
    global _auth_service_instance
    if _auth_service_instance is not None:
        return _auth_service_instance
    with _auth_service_lock:
        if _auth_service_instance is None:
            try:
                _auth_service_instance = AuthService()
            except RuntimeError as error:
                logging.error("Could not initialize account storage (%s).", type(error).__name__)
                raise APIError(503, "Account storage is unavailable.") from None
    return _auth_service_instance


def load_local_environment() -> None:
    env_file = BACKEND_DIR / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#") or "=" not in value:
            continue
        key, raw_value = value.split("=", 1)
        key = key.strip()
        raw_value = raw_value.strip().strip("\"'")
        if key and raw_value and key not in os.environ:
            os.environ[key] = raw_value


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso_utc(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso_utc(value: str) -> dt.datetime:
    normalized = value.replace("Z", "+00:00")
    parsed = dt.datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def validate_location(latitude: float, longitude: float) -> None:
    if not TN_BOUNDS["min_lat"] <= latitude <= TN_BOUNDS["max_lat"]:
        raise APIError(400, "Latitude is outside the Tamil Nadu analysis area.")
    if not TN_BOUNDS["min_lon"] <= longitude <= TN_BOUNDS["max_lon"]:
        raise APIError(400, "Longitude is outside the Tamil Nadu analysis area.")


def validate_end_date(end_date: str | None, now: dt.datetime | None = None) -> dt.date | None:
    if not end_date:
        return None
    try:
        requested = dt.date.fromisoformat(end_date)
    except ValueError as error:
        raise APIError(400, "Historical date must use YYYY-MM-DD.") from error
    current = (now or utc_now()).date()
    if requested < dt.date(1998, 1, 1) or requested > current:
        raise APIError(400, "Choose a date from the IMERG record (1998 onward) through today.")
    return requested


def cache_connection() -> sqlite3.Connection:
    cache_dir = BACKEND_DIR / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(cache_dir / "rainfall.sqlite3", timeout=10)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS api_cache (key TEXT PRIMARY KEY, expires_at REAL NOT NULL, value TEXT NOT NULL)"
    )
    return connection


def cache_get(key: str) -> Any | None:
    with _cache_lock:
        with closing(cache_connection()) as connection:
            with connection:
                row = connection.execute(
                    "SELECT expires_at, value FROM api_cache WHERE key = ?", (key,)
                ).fetchone()
                if not row:
                    return None
                expires_at, value = row
                if expires_at <= time.time():
                    connection.execute("DELETE FROM api_cache WHERE key = ?", (key,))
                    return None
                return json.loads(value)


def cache_set(key: str, value: Any, ttl_seconds: int) -> None:
    encoded = json.dumps(value, separators=(",", ":"), allow_nan=False)
    with _cache_lock:
        with closing(cache_connection()) as connection:
            with connection:
                connection.execute(
                    "INSERT OR REPLACE INTO api_cache(key, expires_at, value) VALUES (?, ?, ?)",
                    (key, time.time() + ttl_seconds, encoded),
                )


def fetch_json(url: str, timeout: int = REQUEST_TIMEOUT_SECONDS) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "FloodGuardAI/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise APIError(502, f"Remote data catalog returned HTTP {error.code}.") from error
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise APIError(502, "Could not retrieve the remote data catalog.") from error


class EarthdataRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        redirected = super().redirect_request(request, response, code, message, headers, new_url)
        if redirected:
            target = urllib.parse.urlsplit(new_url)
            host = (target.hostname or "").lower()
            if target.scheme != "https" or not (
                host == "earthdata.nasa.gov" or host.endswith(".earthdata.nasa.gov")
            ):
                redirected.remove_header("Authorization")
        return redirected


def fetch_text(url: str, token: str | None = None) -> str:
    headers = {"Accept": "text/plain", "User-Agent": "FloodGuardAI/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        opener = urllib.request.build_opener(EarthdataRedirectHandler())
        with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            final_host = urllib.parse.urlparse(response.geturl()).hostname or ""
            if final_host.endswith("earthdata.nasa.gov") and "urs.earthdata.nasa.gov" in response.geturl():
                raise APIError(401, "NASA Earthdata rejected the token. Check it or generate a new user token.")
            content_type = response.headers.get("Content-Type", "")
            body = response.read().decode("utf-8", errors="replace")
            if "text/html" in content_type and "opendap" in url.lower():
                raise APIError(401, "NASA Earthdata authentication is required or the configured token is invalid.")
            return body
    except urllib.error.HTTPError as error:
        if error.code == 401:
            if not token:
                raise APIError(
                    401,
                    "NASA Earthdata authentication is required. Configure a free user token on the backend.",
                ) from error
            raise APIError(401, "NASA Earthdata rejected the token. Check it or generate a new user token.") from error
        if error.code == 403:
            response_body = error.read(2048).decode("utf-8", errors="replace")
            if "Failed to read the DMR++ from S3" in response_body:
                raise APIError(
                    502,
                    "NASA GES DISC OPeNDAP denied access to the IMERG granule in its protected storage (HTTP 403). The numeric subset was not returned.",
                ) from error
            raise APIError(
                403,
                "NASA GES DISC denied access to this data request (HTTP 403). Verify Earthdata Login authorization for the NASA data service.",
            ) from error
        raise APIError(502, f"NASA GES DISC returned HTTP {error.code}.") from error
    except urllib.error.URLError as error:
        raise APIError(502, "Could not reach NASA GES DISC OPeNDAP.") from error
    except TimeoutError as error:
        raise APIError(504, "NASA GES DISC OPeNDAP did not respond before the request timed out.") from error


def cmr_search(start: dt.datetime, end: dt.datetime) -> list[dict[str, Any]]:
    start_text = iso_utc(start)
    end_text = iso_utc(end)
    key = f"cmr:{NASA_COLLECTION}:{start_text}:{end_text}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    query = urllib.parse.urlencode(
        {
            "short_name": NASA_COLLECTION,
            "provider": NASA_PROVIDER,
            "temporal": f"{start_text},{end_text}",
            "sort_key": "start_date",
            "page_size": "400",
        }
    )
    result = fetch_json(f"{NASA_CMR_URL}?{query}")
    entries = result.get("feed", {}).get("entry", [])
    granules = []
    for entry in entries:
        opendap_url = next(
            (
                link.get("href")
                for link in entry.get("links", [])
                if "OPENDAP" in (
                    link.get("rel", "") + " " + link.get("title", "")
                ).upper()
                and link.get("href")
            ),
            None,
        )
        if not opendap_url or not entry.get("time_start") or not entry.get("time_end"):
            continue
        granules.append(
            {
                "id": entry.get("id", entry.get("title", opendap_url)),
                "title": entry.get("title", ""),
                "start": entry["time_start"],
                "end": entry["time_end"],
                "opendap_url": opendap_url,
                "updated": entry.get("updated", ""),
            }
        )
    cache_set(key, granules, 900 if end > utc_now() - dt.timedelta(days=2) else 86400)
    return granules


def parse_ascii_values(document: str) -> list[float]:
    separator = re.search(r"(?m)^\s*-{5,}\s*$", document)
    if separator:
        data_section = document[separator.end():]
    else:
        scalar = re.search(
            r"/Grid/precipitation\.precipitation(?:\[[^\]]+\])+\s*,\s*"
            r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$",
            document,
        )
        if scalar:
            return [float(scalar.group(1))]
        axis = re.search(r"/Grid/(?:[^,\s/]+\.)?(?:lat|lon),\s*(.*)$", document, re.DOTALL)
        if not axis:
            raise APIError(502, "NASA OPeNDAP returned an unsupported ASCII response.")
        data_section = axis.group(1)

    values: list[float] = []
    numeric = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
    for line in data_section.splitlines():
        value_line = line.strip()
        if not value_line or "/" in value_line and not value_line.startswith("["):
            assigned_value = re.search(
                r"=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*[,;]?\s*$",
                value_line,
            )
            if assigned_value:
                values.append(float(assigned_value.group(1)))
            continue
        indexed = re.match(r"^(?:(?:\[\s*\d+\s*\])+\s*)(.*)$", value_line)
        if indexed:
            value_line = indexed.group(1).strip()
        for token in re.split(r"[\s,]+", value_line):
            token = token.strip().rstrip(";,")
            if numeric.fullmatch(token):
                values.append(float(token))
    if not values:
        raise APIError(502, "NASA OPeNDAP returned no numeric values for the requested subset.")
    return values


def parse_precipitation_schema(dds: str) -> tuple[str, list[tuple[str, int]]]:
    declarations = list(
        re.finditer(
            r"\b(?:Float32|Float64|Byte|Int16|UInt16|Int32|UInt32|Int64|UInt64)\s+"
            r"((?:[A-Za-z_]\w*/)*(?:precipitationCal|precipitation))\s*"
            r"((?:\[[^\]]+\])+)\s*;",
            dds,
            re.IGNORECASE,
        )
    )
    declaration = next(
        (item for item in declarations if item.group(1).lower().endswith("precipitationcal")),
        next(
            (item for item in declarations if item.group(1).lower().endswith("precipitation")),
            None,
        ),
    )
    if not declaration:
        raise APIError(502, "IMERG Early granule metadata does not contain its precipitation rate variable.")
    variable = declaration.group(1)
    if "/" not in variable:
        variable = f"Grid/{variable}"
    dimensions = []
    for dimension, size in re.findall(r"\[\s*([A-Za-z_]\w*)\s*=\s*(\d+)\s*\]", declaration.group(2)):
        dimensions.append((dimension.lower(), int(size)))
    if not dimensions or not any("lat" in name for name, _ in dimensions) or not any(
        "lon" in name for name, _ in dimensions
    ):
        raise APIError(502, "IMERG precipitation dimensions do not expose latitude and longitude.")
    return variable, dimensions


def nearest_axis_index(axis: list[float], coordinate: float, wrap_longitude: bool = False) -> int:
    if not axis:
        raise APIError(502, "NASA OPeNDAP returned an empty IMERG coordinate axis.")
    if wrap_longitude:
        coordinate %= 360.0

    def distance(value: float) -> float:
        delta = abs(value - coordinate)
        return min(delta, 360.0 - delta) if wrap_longitude else delta
    return min(range(len(axis)), key=lambda index: distance(axis[index]))


def opendap_ascii_url(base_url: str, expression: str) -> str:
    normalized_expression = expression if expression.startswith("/") else f"/{expression}"
    return f"{base_url}.ascii?{urllib.parse.quote(normalized_expression, safe='/,:=._-')}"


def get_axes(base_url: str, group: str, token: str) -> tuple[list[float], list[float]]:
    cached = _axis_cache.get(group)
    if cached:
        return cached
    latitude = parse_ascii_values(fetch_text(opendap_ascii_url(base_url, f"{group}/lat"), token))
    longitude = parse_ascii_values(fetch_text(opendap_ascii_url(base_url, f"{group}/lon"), token))
    _axis_cache[group] = (latitude, longitude)
    return latitude, longitude


def build_scalar_expression(
    variable: str,
    dimensions: list[tuple[str, int]],
    latitude_index: int,
    longitude_index: int,
) -> str:
    indices = []
    for name, _ in dimensions:
        if "time" in name:
            indices.append(0)
        elif "lat" in name:
            indices.append(latitude_index)
        elif "lon" in name:
            indices.append(longitude_index)
        else:
            raise APIError(502, f"Unsupported IMERG coordinate dimension: {name}.")
    return variable + "".join(f"[{index}]" for index in indices)


def opendap_rate(
    granule: dict[str, Any],
    token: str,
    variable: str,
    dimensions: list[tuple[str, int]],
    latitude_index: int,
    longitude_index: int,
) -> float | None:
    key = f"rate:{granule['id']}:{latitude_index}:{longitude_index}"
    cached = cache_get(key)
    if cached is not None:
        return cached["value"]
    expression = build_scalar_expression(variable, dimensions, latitude_index, longitude_index)
    document = fetch_text(opendap_ascii_url(granule["opendap_url"], expression), token)
    raw_value = parse_ascii_values(document)[-1]
    rate = raw_value if math.isfinite(raw_value) and raw_value >= 0 else None
    cache_set(key, {"value": rate}, 86400 if parse_iso_utc(granule["end"]) < utc_now() - dt.timedelta(days=2) else 1800)
    return rate


def interval_key(value: str) -> dt.datetime:
    return parse_iso_utc(value).replace(second=0, microsecond=0)


def accumulate_rates(
    rate_by_start: dict[dt.datetime, float | None],
    window_end: dt.datetime,
    hours: int,
) -> dict[str, Any]:
    interval = dt.timedelta(minutes=RATE_INTERVAL_MINUTES)
    window_start = window_end - dt.timedelta(hours=hours)
    expected = hours * 60 // RATE_INTERVAL_MINUTES
    observed = 0
    valid_rates: list[float] = []
    for index in range(expected):
        start = window_start + index * interval
        if start not in rate_by_start:
            continue
        observed += 1
        rate = rate_by_start[start]
        if rate is not None and math.isfinite(rate) and rate >= 0:
            valid_rates.append(rate)
    complete = observed == expected and len(valid_rates) == expected
    total = sum(valid_rates) * (RATE_INTERVAL_MINUTES / 60) if complete else None
    return {
        "value_mm": round(total, 3) if total is not None else None,
        "available_intervals": len(valid_rates),
        "observed_granules": observed,
        "expected_intervals": expected,
        "coverage_fraction": round(len(valid_rates) / expected, 4) if expected else 0,
        "complete": complete,
        "window_start_utc": iso_utc(window_start),
        "window_end_utc": iso_utc(window_end),
    }


def accumulate_model(
    model_by_end: dict[dt.datetime, float | None],
    window_end: dt.datetime,
    hours: int,
) -> dict[str, Any]:
    window_start = window_end - dt.timedelta(hours=hours)
    values = []
    for hour in range(1, hours + 1):
        ending = window_start + dt.timedelta(hours=hour)
        value = model_by_end.get(ending)
        if value is None or not math.isfinite(value) or value < 0:
            values.append(None)
        else:
            values.append(value)
    complete = len(values) == hours and all(value is not None for value in values)
    total = sum(value for value in values if value is not None) if complete else None
    return {
        "value_mm": round(total, 3) if total is not None else None,
        "available_hours": sum(value is not None for value in values),
        "expected_hours": hours,
        "coverage_fraction": round(sum(value is not None for value in values) / hours, 4) if hours else 0,
        "complete": complete,
        "window_start_utc": iso_utc(window_start),
        "window_end_utc": iso_utc(window_end),
    }


def build_recent_intensity_series(
    rate_by_start: dict[dt.datetime, float | None],
    granules: list[dict[str, Any]],
    model_by_end: dict[dt.datetime, float | None],
    window_end: dt.datetime,
) -> list[dict[str, Any]]:
    interval = dt.timedelta(minutes=RATE_INTERVAL_MINUTES)
    window_start = window_end - dt.timedelta(days=1)
    granule_by_start = {interval_key(item["start"]): item for item in granules}
    series = []
    for index in range(24 * 60 // RATE_INTERVAL_MINUTES):
        start = window_start + index * interval
        interval_end = start + interval
        granule = granule_by_start.get(start)
        rate = rate_by_start.get(start)
        hour_end = interval_end.replace(minute=0, second=0, microsecond=0)
        if interval_end > hour_end:
            hour_end += dt.timedelta(hours=1)
        model_value = model_by_end.get(hour_end) if interval_end == hour_end else None
        series.append(
            {
                "time_start_utc": iso_utc(start),
                "time_end_utc": (
                    granule["end"]
                    if granule
                    else iso_utc(interval_end - dt.timedelta(milliseconds=1))
                ),
                "rate_mm_per_hour": round(rate, 4) if rate is not None else None,
                "interval_rain_mm": (
                    round(rate * RATE_INTERVAL_MINUTES / 60, 4)
                    if rate is not None
                    else None
                ),
                "open_meteo_hour_end_utc": iso_utc(hour_end) if model_value is not None else None,
                "open_meteo_hourly_precip_mm": (
                    round(model_value, 4) if model_value is not None else None
                ),
                "missing": rate is None,
            }
        )
    return series


def fetch_open_meteo(
    latitude: float,
    longitude: float,
    start: dt.datetime,
    end: dt.datetime,
    recent: bool,
) -> tuple[dict[dt.datetime, float | None], dict[str, Any]]:
    start_date = start.date().isoformat()
    end_date = end.date().isoformat()
    endpoint = OPEN_METEO_FORECAST_URL if recent else OPEN_METEO_ARCHIVE_URL
    params = {
        "latitude": f"{latitude:.5f}",
        "longitude": f"{longitude:.5f}",
        "hourly": "precipitation",
        "timezone": "UTC",
        "start_date": start_date,
        "end_date": end_date,
    }
    if recent:
        params.pop("start_date")
        params.pop("end_date")
        params["past_days"] = "8"
        params["forecast_days"] = "1"
    url = f"{endpoint}?{urllib.parse.urlencode(params)}"
    key = f"openmeteo:{endpoint}:{latitude:.3f}:{longitude:.3f}:{start_date}:{end_date}"
    cached = cache_get(key)
    response = cached if cached is not None else fetch_json(url)
    if cached is None:
        cache_set(key, response, 1800 if recent else 86400)
    hourly = response.get("hourly", {})
    times = hourly.get("time", [])
    values = hourly.get("precipitation", [])
    model_by_end: dict[dt.datetime, float | None] = {}
    for timestamp, value in zip(times, values):
        parsed_time = dt.datetime.fromisoformat(timestamp).replace(tzinfo=dt.timezone.utc)
        model_by_end[parsed_time] = float(value) if value is not None else None
    metadata = {
        "source": "Open-Meteo Forecast API" if recent else "Open-Meteo Historical Weather API",
        "retrieved_at_utc": iso_utc(utc_now()),
        "model_latitude": response.get("latitude"),
        "model_longitude": response.get("longitude"),
        "temporal_resolution": "1 hour",
        "quantity": "precipitation accumulation in the preceding hour (mm)",
        "is_reanalysis": not recent,
    }
    return model_by_end, metadata


def choose_analysis_end(granules: list[dict[str, Any]], requested_date: dt.date | None) -> tuple[dt.datetime, dict[str, Any]]:
    if requested_date:
        target = [granule for granule in granules if parse_iso_utc(granule["start"]).date() == requested_date]
        if not target:
            raise APIError(404, "NASA GES DISC has no IMERG Early granule for the selected date.")
    else:
        target = granules
    latest = max(target, key=lambda item: parse_iso_utc(item["end"]))
    interval_boundary = parse_iso_utc(latest["start"]) + dt.timedelta(
        minutes=RATE_INTERVAL_MINUTES
    )
    aligned_end = interval_boundary.replace(minute=0, second=0, microsecond=0)
    if interval_boundary > aligned_end:
        aligned_end += dt.timedelta(hours=1)
    if aligned_end <= dt.datetime(1998, 1, 1, tzinfo=dt.timezone.utc):
        raise APIError(404, "No complete hourly comparison window is available.")
    return aligned_end, latest


def deduplicate_granules(granules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for granule in granules:
        key = granule["start"]
        current = unique.get(key)
        if current is None or granule.get("updated", "") > current.get("updated", ""):
            unique[key] = granule
    return sorted(unique.values(), key=lambda item: item["start"])


def analyze_rainfall(
    latitude: float,
    longitude: float,
    location_name: str,
    end_date_text: str | None = None,
) -> dict[str, Any]:
    validate_location(latitude, longitude)
    now = utc_now()
    requested_date = validate_end_date(end_date_text, now)
    token = os.environ.get("NASA_EARTHDATA_TOKEN", "").strip()
    if not token:
        raise APIError(
            503,
            "NASA Earthdata token is not configured on the backend. Create a free Earthdata Login user token and set NASA_EARTHDATA_TOKEN in backend/.env.",
        )

    if requested_date:
        target_start = dt.datetime.combine(requested_date, dt.time.min, dt.timezone.utc)
        target_end = target_start + dt.timedelta(days=1)
        query_start = target_start - dt.timedelta(days=7)
        query_end = target_end
    else:
        query_end = now
        query_start = now - dt.timedelta(days=8)

    granules = deduplicate_granules(cmr_search(query_start, query_end))
    if not granules:
        raise APIError(404, "NASA CMR returned no IMERG Early granules for the selected date range.")
    analysis_end, latest_granule = choose_analysis_end(granules, requested_date)
    window_start = analysis_end - dt.timedelta(days=7)
    analysis_granules = [
        granule
        for granule in granules
        if parse_iso_utc(granule["start"]) >= window_start
        and parse_iso_utc(granule["end"]) <= analysis_end
    ]

    latest_url = latest_granule["opendap_url"]
    schema_key = urllib.parse.urlparse(latest_url).path.split("/granules/")[0]
    schema = _schema_cache.get(schema_key)
    if schema is None:
        dds = fetch_text(f"{latest_url}.dds", token)
        schema = parse_precipitation_schema(dds)
        _schema_cache[schema_key] = schema
    variable, dimensions = schema
    group = variable.rsplit("/", 1)[0] if "/" in variable else "Grid"
    axis_key = f"{schema_key}:{group}"
    axes = _axis_cache.get(axis_key)
    if axes is None:
        axes = get_axes(latest_url, group, token)
        _axis_cache[axis_key] = axes
    latitude_axis, longitude_axis = axes
    latitude_index = nearest_axis_index(latitude_axis, latitude)
    longitude_index = nearest_axis_index(longitude_axis, longitude, wrap_longitude=True)

    def read_rate(granule: dict[str, Any]) -> tuple[str, float | None]:
        return granule["start"], opendap_rate(
            granule, token, variable, dimensions, latitude_index, longitude_index
        )

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_PARALLEL_OPENDAP) as executor:
            fetched_rates = list(executor.map(read_rate, analysis_granules))
    except APIError:
        raise
    except Exception as error:
        logging.exception("Unexpected IMERG numeric subset retrieval failure.")
        raise APIError(502, "NASA IMERG numeric subset retrieval failed. No rainfall values were substituted.") from error

    rate_by_start = {interval_key(start): rate for start, rate in fetched_rates}
    expected = 7 * 24 * 2
    for index in range(expected):
        rate_by_start.setdefault(window_start + dt.timedelta(minutes=30 * index), None)

    recent_model = window_start >= now - dt.timedelta(days=8)
    model_error = None
    try:
        model_by_end, model_metadata = fetch_open_meteo(
            latitude, longitude, window_start, analysis_end, recent_model
        )
    except APIError as error:
        model_by_end = {}
        model_metadata = {
            "source": "Open-Meteo unavailable",
            "retrieved_at_utc": iso_utc(utc_now()),
            "temporal_resolution": "1 hour",
            "quantity": "precipitation accumulation in the preceding hour (mm)",
        }
        model_error = error.message

    periods = {}
    for hours in (24, 48, 72, 168):
        periods[f"{hours}h"] = {
            "imerg": accumulate_rates(rate_by_start, analysis_end, hours),
            "open_meteo": accumulate_model(model_by_end, analysis_end, hours),
        }

    daily_trend = []
    for day_offset in range(6, -1, -1):
        day_end = analysis_end - dt.timedelta(days=day_offset)
        daily_trend.append(
            {
                "date": (day_end - dt.timedelta(days=1)).date().isoformat(),
                "window_start_utc": iso_utc(day_end - dt.timedelta(days=1)),
                "window_end_utc": iso_utc(day_end),
                "imerg": accumulate_rates(rate_by_start, day_end, 24),
                "open_meteo": accumulate_model(model_by_end, day_end, 24),
            }
        )

    latest_rate = rate_by_start.get(interval_key(latest_granule["start"]))
    if interval_key(latest_granule["start"]) not in rate_by_start:
        latest_rate = opendap_rate(
            latest_granule, token, variable, dimensions, latitude_index, longitude_index
        )
    recent_series = build_recent_intensity_series(
        rate_by_start,
        analysis_granules,
        model_by_end,
        analysis_end,
    )

    retrieval_time = utc_now()
    latest_observation_end = parse_iso_utc(latest_granule["end"])
    nominal_latency_hours = 4
    actual_latency_hours = max(
        0, (retrieval_time - latest_observation_end).total_seconds() / 3600
    )
    version_match = re.search(r"\.V(\d+[A-Z]?)\.", latest_granule.get("title", ""))
    product_version = version_match.group(1) if version_match else "as cataloged by NASA CMR"
    return {
        "location": {
            "name": location_name,
            "latitude": latitude,
            "longitude": longitude,
            "grid_latitude": latitude_axis[latitude_index],
            "grid_longitude": longitude_axis[longitude_index],
            "spatial_resolution": "0.1 degree (~10 km)",
            "spatial_method": "Nearest native IMERG grid cell; not a district-wide spatial average.",
        },
        "product": {
            "name": "GPM IMERG Early Run",
            "collection": NASA_COLLECTION,
            "version": product_version,
            "variable": variable,
            "units": f"{variable.rsplit('/', 1)[-1]} rate in mm/hour",
            "temporal_resolution": "30 minutes",
            "nominal_latency_hours": nominal_latency_hours,
            "actual_latest_latency_hours": round(actual_latency_hours, 2) if not requested_date else None,
            "historical_selection": requested_date is not None,
            "source_url": "https://disc.gsfc.nasa.gov/datasets/GPM_3IMERGHHE_07/summary",
            "data_access": "NASA GES DISC OPeNDAP using authenticated scalar/spatial subsetting",
        },
        "observation": {
            "time_start_utc": latest_granule["start"],
            "time_end_utc": latest_granule["end"],
            "rate_mm_per_hour": round(latest_rate, 4) if latest_rate is not None else None,
            "interval_rain_mm": round(latest_rate * 0.5, 4) if latest_rate is not None else None,
            "missing": latest_rate is None,
        },
        "analysis_window_end_utc": iso_utc(analysis_end),
        "retrieved_at_utc": iso_utc(retrieval_time),
        "accumulations": periods,
        "daily_trend": daily_trend,
        "intensity_series": recent_series,
        "hourly_model_series": [
            {
                "time_end_utc": iso_utc(window_start + dt.timedelta(hours=hour)),
                "precipitation_mm": (
                    round(model_by_end[window_start + dt.timedelta(hours=hour)], 4)
                    if model_by_end.get(window_start + dt.timedelta(hours=hour)) is not None
                    else None
                ),
            }
            for hour in range(1, 7 * 24 + 1)
        ],
        "missing_interval_count": sum(
            rate_by_start.get(window_start + dt.timedelta(minutes=30 * index)) is None
            for index in range(expected)
        ),
        "expected_interval_count": expected,
        "model": model_metadata,
        "model_error": model_error,
        "attribution": "NASA Global Precipitation Measurement (GPM) IMERG Early Run, distributed by NASA GES DISC; Open-Meteo estimates are shown separately.",
    }


def health_payload() -> dict[str, Any]:
    load_local_environment()
    return {
        "service": "FloodGuard Rainfall Analytics",
        "status": "token_configured_not_verified" if os.environ.get("NASA_EARTHDATA_TOKEN", "").strip() else "awaiting_earthdata_token",
        "earthdata_token_configured": bool(os.environ.get("NASA_EARTHDATA_TOKEN", "").strip()),
        "product": NASA_COLLECTION,
        "processing": "NASA IMERG numerical precipitation-rate values, never GIBS image pixels.",
    }


def read_dashboard_file(request_path: str) -> tuple[int, str, bytes]:
    normalized_path = urllib.parse.unquote(request_path.split("?", 1)[0]).lstrip("/")
    candidate = (DIST_DIR / normalized_path).resolve()
    try:
        candidate.relative_to(DIST_DIR.resolve())
    except ValueError:
        return 403, "text/plain; charset=utf-8", b"Forbidden"
    if not normalized_path or not candidate.is_file():
        candidate = DIST_DIR / "index.html"
    if not candidate.is_file():
        return 503, "text/plain; charset=utf-8", b"Build client first with npm run build."
    content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
    return 200, content_type, candidate.read_bytes()


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "FloodGuardBackend/1.0"

    def end_headers(self) -> None:
        origin = self.headers.get("Origin", "")
        configured = {
            item.strip()
            for item in os.environ.get(
                "DASHBOARD_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if item.strip()
        }
        if origin in configured:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        load_local_environment()
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/api/health":
            self._send_json(200, health_payload())
            return
        if parsed.path == "/api/auth/me":
            self._serve_current_user()
            return
        if parsed.path == "/api/user/records":
            self._serve_user_records(urllib.parse.parse_qs(parsed.query))
            return


        if parsed.path == "/api/model/recent-evaluation":
            try:
                report_path = (
                    BACKEND_DIR / ".cache"
                    / "gfm_20261203_pilot_evaluation.json"
                )

                report = json.loads(
                    report_path.read_text(encoding="utf-8")
                )

                if report.get("status") != (
                    "exploratory_recent_event_evaluation"
                ):
                    raise ValueError("Invalid evaluation report")

                self._send_json(200, {
                    "samples": report["samples"],
                    "flooded_samples": report["flooded_samples"],
                    "events": report["events"],
                    "spatial_blocks": report["spatial_blocks"],
                    "metrics": report["metrics"],
                    "predictions_enabled": False
                })

            except (OSError, ValueError, KeyError, TypeError):
                self._send_json(404, {
                    "error": "Evaluation report unavailable."
                })

            return


        if parsed.path == "/api/alerts/official":
            from official_alerts import get_tamil_alerts

            self._send_json(200, get_tamil_alerts())
            return

        if parsed.path == "/api/forecast/river":
            from river_forecast import (
                get_river_outlook,
                RiverForecastError
            )

            query = urllib.parse.parse_qs(parsed.query)

            try:
                latitude = float(query.get("lat", [""])[0])
                longitude = float(query.get("lon", [""])[0])

                self._send_json(
                    200,
                    get_river_outlook(latitude, longitude)
                )
            except ValueError:
                self._send_json(
                    400,
                    {"error": "Invalid regional coordinates."}
                )
            except RiverForecastError as error:
                self._send_json(502, {"error": str(error)})

            return

        if parsed.path == "/api/model/features":
            self._serve_live_features(
                urllib.parse.parse_qs(parsed.query)
            )
            return
        if parsed.path == "/api/model/readiness":
            payload = get_model_readiness()

            if payload.get("status") == "research_evaluation_available":
                from portable_model import get_portable_execution_status

                execution = get_portable_execution_status()

                payload["portable_execution"] = execution

                if execution["artifact_loaded"]:
                    payload["reason"] = (
                        "Portable Random Forest loaded and synthetic "
                        "execution verified. Live predictions remain disabled."
                    )

            self._send_json(200, payload)
            return
        if parsed.path == "/api/analytics/rainfall":
            self._serve_analysis(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/flood-detection/study":
            self._serve_flood_study(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/flood-detection/analysis":
            self._serve_flood_analysis(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/flood-detection/extent.geojson":
            self._serve_flood_extent(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path.startswith("/api/"):
            self._send_json(404, {"error": "API route not found."})
            return
        status, content_type, body = read_dashboard_file(parsed.path)
        self._send_response(status, content_type, body)

    def do_POST(self) -> None:
        load_local_environment()
        path = urllib.parse.urlsplit(self.path).path
        if path not in {
            "/api/auth/register",
            "/api/auth/login",
            "/api/auth/logout",
            "/api/auth/change-password",
            "/api/user/records",
            "/api/model/predict",
        }:
            self._send_json(404, {"error": "API route not found."})
            return
        if not self._request_origin_allowed():
            self._send_json(403, {"error": "Request origin is not allowed."})
            return
        client_key = self.client_address[0]
        if path == "/api/auth/login":
            retry_after = _login_retry_after(client_key)
            if retry_after:
                self._send_json(
                    429,
                    {"error": "Too many sign-in attempts. Try again later."},
                    {"Cache-Control": "no-store", "Retry-After": str(retry_after)},
                )
                return

        try:
            if path == "/api/auth/register":
                self._register_account()
            elif path == "/api/auth/login":
                self._login_account()
            elif path == "/api/auth/change-password":
                self._change_password()
            elif path == "/api/user/records":
                self._create_user_record()
            elif path == "/api/model/predict":
                self._predict_flood_susceptibility()
            else:
                self._logout_account()
        except APIError as error:
            self._send_json(error.status, {"error": error.message}, {"Cache-Control": "no-store"})
        except Exception as error:
            logging.error("Account request failed (%s).", type(error).__name__)
            self._send_json(
                503,
                {"error": "Account service is temporarily unavailable."},
                {"Cache-Control": "no-store"},
            )

    def do_DELETE(self) -> None:
        load_local_environment()
        path = urllib.parse.urlsplit(self.path).path
        prefix = "/api/user/records/"
        if not path.startswith(prefix):
            self._send_json(404, {"error": "API route not found."})
            return
        if not self._request_origin_allowed():
            self._send_json(403, {"error": "Request origin is not allowed."})
            return
        record_id = path[len(prefix):]
        if not re.fullmatch(r"[a-fA-F0-9]{32}", record_id):
            self._send_json(404, {"error": "Saved record not found."})
            return
        try:
            user = self._require_authenticated_user()
            deleted = auth_service().delete_record(user["id"], record_id)
            self._send_json(
                200 if deleted else 404,
                {"ok": True} if deleted else {"error": "Saved record not found."},
                {"Cache-Control": "no-store"},
            )
        except APIError as error:
            self._send_json(error.status, {"error": error.message}, {"Cache-Control": "no-store"})
        except Exception as error:
            logging.error("Saved record deletion failed (%s).", type(error).__name__)
            self._send_json(503, {"error": "Saved record service is temporarily unavailable."})

    def _require_authenticated_user(self) -> dict[str, str]:
        token = self._auth_cookie_token()
        user = auth_service().get_session(token) if token else None
        if user is None:
            raise APIError(401, "Sign in to access your saved account data.")
        return user

    def _serve_user_records(self, query: dict[str, list[str]]) -> None:
        try:
            user = self._require_authenticated_user()
            kind = query.get("kind", [None])[0]
            if kind is not None and kind not in RECORD_KINDS:
                raise APIError(400, "Unsupported saved record type.")
            records = auth_service().list_records(user["id"], kind)
            self._send_json(200, {"records": records}, {"Cache-Control": "no-store"})
        except APIError as error:
            self._send_json(error.status, {"error": error.message}, {"Cache-Control": "no-store"})
        except Exception as error:
            logging.error("Saved record lookup failed (%s).", type(error).__name__)
            self._send_json(503, {"error": "Saved record service is temporarily unavailable."})

    def _create_user_record(self) -> None:
        user = self._require_authenticated_user()
        payload = self._read_json_body(max_bytes=MAX_RECORD_BODY_BYTES)
        kind = payload.get("kind")
        title = payload.get("title")
        record_payload = payload.get("payload")
        if not isinstance(kind, str) or kind not in RECORD_KINDS:
            raise APIError(400, "Unsupported saved record type.")
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
            raise APIError(400, "Record title must contain 1-120 characters.")
        if not isinstance(record_payload, dict):
            raise APIError(400, "Saved record payload must be a JSON object.")
        try:
            json.dumps(record_payload, allow_nan=False)
        except (TypeError, ValueError):
            raise APIError(400, "Saved record payload contains invalid numeric values.") from None
        created_at = iso_utc(utc_now())
        record = auth_service().create_record(
            user["id"], kind, title.strip(), created_at, record_payload
        )
        self._send_json(201, {"record": record}, {"Cache-Control": "no-store"})

    def _predict_flood_susceptibility(self) -> None:
        self._require_authenticated_user()
        payload = self._read_json_body()
        try:
            result = predict_susceptibility(payload.get("features"))
        except ValueError as error:
            raise APIError(400, str(error)) from None
        except RuntimeError as error:
            raise APIError(503, str(error)) from None
        self._send_json(200, result, {"Cache-Control": "no-store"})

    def _serve_current_user(self) -> None:
        try:
            token = self._auth_cookie_token()
            user = auth_service().get_session(token) if token else None
            if user is None:
                self._send_json(
                    401,
                    {"user": None},
                    {"Cache-Control": "no-store"},
                )
                return
            self._send_json(200, {"user": user}, {"Cache-Control": "no-store"})
        except APIError as error:
            self._send_json(error.status, {"error": error.message}, {"Cache-Control": "no-store"})
        except Exception as error:
            logging.error("Account session lookup failed (%s).", type(error).__name__)
            self._send_json(
                503,
                {"error": "Account service is temporarily unavailable."},
                {"Cache-Control": "no-store"},
            )

    def _register_account(self) -> None:
        if os.environ.get("AUTH_REGISTRATION_ENABLED", "true").strip().lower() in {
            "0", "false", "no", "off",
        }:
            raise APIError(403, "New account registration is disabled.")
        payload = self._read_json_body()
        try:
            user = auth_service().register_user(payload.get("username"), payload.get("password"))
        except ValueError as error:
            status = 409 if str(error) == "Username is unavailable" else 400
            raise APIError(status, str(error)) from None
        token = auth_service().create_session(user["id"], AUTH_COOKIE_MAX_AGE)
        self._send_json(
            201,
            {"user": user},
            {
                "Cache-Control": "no-store",
                "Set-Cookie": self._auth_cookie(token, AUTH_COOKIE_MAX_AGE),
            },
        )

    def _login_account(self) -> None:
        payload = self._read_json_body()
        service = auth_service()
        user = service.authenticate_user(payload.get("username"), payload.get("password"))
        if user is None:
            _record_login_failure(self.client_address[0])
            raise APIError(401, "Invalid username or password.")
        _clear_login_failures(self.client_address[0])
        token = service.create_session(user["id"], AUTH_COOKIE_MAX_AGE)
        self._send_json(
            200,
            {"user": user},
            {
                "Cache-Control": "no-store",
                "Set-Cookie": self._auth_cookie(token, AUTH_COOKIE_MAX_AGE),
            },
        )

    def _change_password(self) -> None:
        user = self._require_authenticated_user()
        payload = self._read_json_body()
        try:
            auth_service().change_password(
                user["id"],
                payload.get("current_password"),
                payload.get("new_password"),
            )
        except ValueError as error:
            raise APIError(400, str(error)) from None
        token = auth_service().create_session(user["id"], AUTH_COOKIE_MAX_AGE)
        self._send_json(
            200,
            {"user": user},
            {
                "Cache-Control": "no-store",
                "Set-Cookie": self._auth_cookie(token, AUTH_COOKIE_MAX_AGE),
            },
        )

    def _logout_account(self) -> None:
        token = self._auth_cookie_token()
        if token:
            auth_service().revoke_session(token)
        self._send_json(
            200,
            {"ok": True},
            {
                "Cache-Control": "no-store",
                "Set-Cookie": self._auth_cookie("", 0),
            },
        )

    def _read_json_body(self, max_bytes: int = 8192) -> dict[str, Any]:
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise APIError(415, "Send account requests as application/json.")
        raw_length = self.headers.get("Content-Length", "")
        if not raw_length.isdecimal():
            raise APIError(400, "A valid Content-Length header is required.")
        length = int(raw_length)
        if not 1 <= length <= max_bytes:
            raise APIError(413, "Account request body exceeds the allowed size.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise APIError(400, "Account request body must be valid JSON.") from None
        if not isinstance(payload, dict):
            raise APIError(400, "Account request body must be a JSON object.")
        return payload

    def _auth_cookie_token(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        morsel = cookie.get(AUTH_COOKIE_NAME)
        return morsel.value if morsel is not None else None

    def _auth_cookie(self, token: str, max_age: int) -> str:
        secure = os.environ.get("SESSION_COOKIE_SECURE", "").strip().lower() in {
            "1", "true", "yes", "on",
        }
        same_site = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax").strip().capitalize()
        if same_site not in {"Lax", "Strict", "None"}:
            raise ValueError("SESSION_COOKIE_SAMESITE must be Lax, Strict, or None")
        if same_site == "None" and not secure:
            raise ValueError("SameSite=None cookies require SESSION_COOKIE_SECURE=true")
        cookie = (
            f"{AUTH_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite={same_site}; "
            f"Max-Age={max_age}"
        )
        if secure:
            cookie += "; Secure"
        return cookie

    def _request_origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        configured = {
            item.strip()
            for item in os.environ.get(
                "DASHBOARD_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if item.strip()
        }
        if origin in configured:
            return True
        host = self.headers.get("Host", "")
        scheme = self.headers.get("X-Forwarded-Proto", "http").split(",", 1)[0].strip()
        return bool(host) and origin == f"{scheme}://{host}"


    def _serve_live_features(
        self, query: dict[str, list[str]]
    ) -> None:

        try:
            latitude = float(query.get("lat", [""])[0])
            longitude = float(query.get("lon", [""])[0])
            name = query.get(
                "name", ["Selected location"]
            )[0][:80]

            if not (
                8 <= latitude <= 14
                and 76 <= longitude <= 81
            ):
                raise ValueError("Location outside region.")

        except (ValueError, TypeError, IndexError):
            self._send_json(400, {
                "error": "Invalid regional coordinates."
            })
            return

        project = os.environ.get(
            "FLOODGUARD_EE_PROJECT", ""
        ).strip()

        if not project:
            self._send_json(503, {
                "error": "Earth Engine project is not configured."
            })
            return

        try:
            from live_features import assemble_live_features

            rainfall = analyze_rainfall(
                latitude, longitude, name, None
            )

            payload = assemble_live_features(
                project,
                latitude,
                longitude,
                name,
                rainfall
            )

            self._send_json(
                200,
                payload,
                {"Cache-Control": "no-store"}
            )

        except APIError as error:
            self._send_json(
                error.status,
                {"error": error.message}
            )

        except Exception as error:
            logging.warning(
                "Live feature retrieval failed: %s",
                type(error).__name__
            )

            self._send_json(502, {
                "error": (
                    "Complete satellite and terrain features "
                    "could not be retrieved. No prediction "
                    "was produced."
                )
            })

    def _serve_analysis(self, query: dict[str, list[str]]) -> None:
        try:
            latitude = float(query.get("lat", [""])[0])
            longitude = float(query.get("lon", [""])[0])
            location_name = query.get("name", ["Selected location"])[0][:80]
            end_date = query.get("end_date", [None])[0]
            payload = analyze_rainfall(latitude, longitude, location_name, end_date)
            self._send_json(200, payload)
        except ValueError:
            self._send_json(400, {"error": "Latitude and longitude must be numeric."})
        except APIError as error:
            self._send_json(error.status, {"error": error.message})
        except Exception:
            logging.exception("Unhandled rainfall analysis request failure.")
            self._send_json(500, {"error": "Rainfall analysis failed. No substitute measurements were returned."})

    def _serve_flood_study(self, query: dict[str, list[str]]) -> None:
        try:
            refresh = query.get("refresh", ["0"])[0] == "1"
            self._send_json(200, get_flood_study(refresh=refresh, study_id=query.get("study_id", ["michaung-chennai"])[0]))
        except FloodDetectionError as error:
            self._send_json(error.status, {"error": error.message})
        except Exception:
            logging.exception("Unhandled Sentinel-1 flood-study catalog request failure.")
            self._send_json(500, {"error": "Sentinel-1 acquisition discovery failed."})

    def _serve_flood_analysis(self, query: dict[str, list[str]]) -> None:
        try:
            before_id = query.get("before_id", [""])[0]
            after_id = query.get("after_id", [""])[0]
            refresh = query.get("refresh", ["0"])[0] == "1"
            self._send_json(
                200,
                get_flood_analysis(before_id, after_id, refresh=refresh, study_id=query.get("study_id", ["michaung-chennai"])[0]),
            )
        except FloodDetectionError as error:
            self._send_json(error.status, {"error": error.message})
        except Exception:
            logging.exception("Unhandled Sentinel-1 raster processing failure.")
            self._send_json(500, {"error": "Sentinel-1 raster analysis failed without returning a substitute result."})

    def _serve_flood_extent(self, query: dict[str, list[str]]) -> None:
        try:
            before_id = query.get("before_id", [""])[0]
            after_id = query.get("after_id", [""])[0]
            path = get_flood_extent_geojson_path(before_id, after_id, study_id=query.get("study_id", ["michaung-chennai"])[0])
            body = path.read_bytes()
            self._send_response(
                200,
                "application/geo+json; charset=utf-8",
                body,
                {"Cache-Control": "private, max-age=3600"},
            )
        except FloodDetectionError as error:
            self._send_json(error.status, {"error": error.message})
        except OSError:
            self._send_json(500, {"error": "The cached Sentinel-1 extent overlay could not be read."})

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, allow_nan=False).encode("utf-8")
        self._send_response(
            status,
            "application/json; charset=utf-8",
            body,
            headers,
        )

    def _send_response(
        self,
        status: int,
        content_type: str,
        body: bytes,
        headers: dict[str, str] | None = None,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            self.close_connection = True
            logging.info("Client disconnected while receiving HTTP %d response.", status)

    def log_message(self, format_string: str, *args: Any) -> None:
        message = format_string % args
        if "/api/analytics/rainfall" in message:
            message = message.split("?", 1)[0]
        super().log_message("%s", message)


def main() -> None:
    load_local_environment()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8787"))
    server = ThreadingHTTPServer((host, port), RequestHandler)
    print(f"FloodGuard backend listening on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
