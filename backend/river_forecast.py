
import json
import math
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode
from urllib.request import urlopen


class RiverForecastError(RuntimeError):
    pass


def get_river_outlook(latitude, longitude):

    if not (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and 8 <= latitude <= 14
        and 76 <= longitude <= 81
    ):
        raise ValueError("Invalid regional coordinates.")

    fields = [
        "river_discharge_mean",
        "river_discharge_p25",
        "river_discharge_p75"
    ]

    query = urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "daily": ",".join(fields),
        "forecast_days": 7,
        "timezone": "GMT"
    })

    url = (
        "https://flood-api.open-meteo.com/v1/flood?"
        + query
    )

    try:
        with urlopen(url, timeout=45) as response:
            payload = json.load(response)

        daily = payload["daily"]

        today = datetime.now(timezone.utc).date()

        expected = [
            (today + timedelta(days=i)).isoformat()
            for i in range(7)
        ]

        if daily["time"] != expected:
            raise ValueError("Unexpected forecast dates.")

        if payload["utc_offset_seconds"] != 0:
            raise ValueError("Unexpected timezone.")

        for field in fields:
            if len(daily[field]) != 7:
                raise ValueError("Incomplete forecast.")

            if payload["daily_units"][field] != "m\u00b3/s":
                raise ValueError("Unexpected discharge unit.")


        missing = sum(
            value is None
            for field in fields
            for value in daily[field]
        )

        if missing:
            grid_lat = float(payload["latitude"])
            grid_lon = float(payload["longitude"])

            if not (
                math.isfinite(grid_lat)
                and math.isfinite(grid_lon)
                and -90 <= grid_lat <= 90
                and -180 <= grid_lon <= 180
            ):
                raise ValueError("Invalid model grid.")

            reason = (
                "No modeled river discharge values are available "
                "at this forecast grid."
                if missing == 21
                else "The river discharge forecast is incomplete."
            )

            return {
                "available": False,
                "reason": reason,
                "source": "Copernicus GloFAS via Open-Meteo",
                "requested_latitude": latitude,
                "requested_longitude": longitude,
                "grid_latitude": grid_lat,
                "grid_longitude": grid_lon,
                "retrieved_at_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
                "river_identity_verified": False,
                "forecast": [],
                "flood_risk_probability": None
            }

        records = []

        for i, day in enumerate(expected):

            mean, low, high = [
                float(daily[field][i])
                for field in fields
            ]

            if not all(
                math.isfinite(v) and v >= 0
                for v in (mean, low, high)
            ) or low > high:
                raise ValueError("Invalid discharge values.")

            records.append({
                "date": day,
                "mean": mean,
                "p25": low,
                "p75": high
            })

        grid_lat = float(payload["latitude"])
        grid_lon = float(payload["longitude"])

        if not (
            math.isfinite(grid_lat)
            and math.isfinite(grid_lon)
            and -90 <= grid_lat <= 90
            and -180 <= grid_lon <= 180
        ):
            raise ValueError("Invalid model grid.")

    except Exception as error:
        raise RiverForecastError(
            "River forecast unavailable or incomplete."
        ) from error

    return {
        "source": "Copernicus GloFAS via Open-Meteo",
        "requested_latitude": latitude,
        "requested_longitude": longitude,
        "grid_latitude": grid_lat,
        "grid_longitude": grid_lon,
        "retrieved_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "river_identity_verified": False,
        "units": "m\u00b3/s",
        "forecast": records,
        "flood_risk_probability": None
    }
