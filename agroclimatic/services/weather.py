"""
Daily weather from Open-Meteo (https://open-meteo.com): free, no key, CC BY 4.0.

The forecast API returns up to 92 past days and 16 forecast days from weather models; the archive
API returns ERA5 reanalysis from 1940 to about five days ago. Values are modelled for a grid cell
(about 1–25 km), not measured at the nursery, so they describe the outdoor weather of the area.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

import requests

from ..data.store import Store

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT = 20

# Open-Meteo daily variable → WeatherDay field
DAILY = {
    "temperature_2m_min": "tempMin",
    "temperature_2m_max": "tempMax",
    "temperature_2m_mean": "tempMean",
    "relative_humidity_2m_mean": "humidity",
    "precipitation_sum": "precipitation",
    "shortwave_radiation_sum": "radiation",
    "et0_fao_evapotranspiration": "et0",
    "wind_speed_10m_max": "windMax",
}
SITE_KEY = "weather-site"


class WeatherError(RuntimeError):
    pass


@dataclass
class Site:
    name: str
    latitude: float
    longitude: float
    timezone: str = "auto"

    def to_json(self) -> str:
        return json.dumps(self.__dict__)


def get_site(store: Store) -> Site | None:
    raw = store.get_meta(SITE_KEY)
    if not raw:
        return None
    try:
        return Site(**json.loads(raw))
    except (TypeError, ValueError):
        return None


def set_site(store: Store, site: Site) -> None:
    if not (-90 <= site.latitude <= 90 and -180 <= site.longitude <= 180):
        raise WeatherError("Latitude must be between −90 and 90 and longitude between −180 and 180.")
    store.set_meta(SITE_KEY, site.to_json())


def _get(url: str, params: dict) -> dict:
    try:
        res = requests.get(url, params=params, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise WeatherError(
            f"Could not reach Open-Meteo ({e.__class__.__name__}). Check the internet connection."
        ) from e
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code != 200 or body.get("error"):
        raise WeatherError(f"Open-Meteo refused the request: {body.get('reason') or res.status_code}")
    return body


def search_places(name: str, count: int = 5) -> list[dict]:
    """Places matching a name: {name, admin1, country, latitude, longitude, timezone}."""
    if len(name.strip()) < 2:
        return []
    body = _get(GEOCODE_URL, {"name": name.strip(), "count": count, "language": "en", "format": "json"})
    return body.get("results") or []


def parse_daily(body: dict, today: str) -> list[dict]:
    """Open-Meteo `daily` block → WeatherDay records (days without temperatures are skipped)."""
    daily = body.get("daily") or {}
    times = daily.get("time") or []
    out = []
    for i, d in enumerate(times):
        row = {field: (daily.get(var) or [None] * len(times))[i] for var, field in DAILY.items()}
        if row["tempMin"] is None or row["tempMax"] is None:
            continue  # beyond the end of the data
        if row["tempMean"] is None:
            row["tempMean"] = (row["tempMin"] + row["tempMax"]) / 2
        out.append(
            {
                **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items()},
                "id": f"wx-{d}",
                "date": d,
                "forecast": d >= today,
                "source": "Open-Meteo forecast" if d >= today else "Open-Meteo",
            }
        )
    return out


def fetch_recent(site: Site, past_days: int = 92, forecast_days: int = 7) -> tuple[list[dict], str]:
    """Past days and forecast; returns (records, the site's local date today)."""
    body = _get(
        FORECAST_URL,
        {
            "latitude": site.latitude,
            "longitude": site.longitude,
            "daily": ",".join(DAILY),
            "timezone": site.timezone or "auto",
            "past_days": past_days,
            "forecast_days": forecast_days,
        },
    )
    times = (body.get("daily") or {}).get("time") or []
    # The series starts `past_days` before the site's today.
    today = times[past_days] if len(times) > past_days else date.today().isoformat()
    return parse_daily(body, today), today


def fetch_history(site: Site, start: str, end: str) -> list[dict]:
    """ERA5 reanalysis between two ISO dates (inclusive)."""
    if start > end:
        raise WeatherError("The start date is after the end date.")
    body = _get(
        ARCHIVE_URL,
        {
            "latitude": site.latitude,
            "longitude": site.longitude,
            "daily": ",".join(DAILY),
            "timezone": site.timezone or "auto",
            "start_date": start,
            "end_date": end,
        },
    )
    rows = parse_daily(body, "9999-12-31")
    for r in rows:
        r["source"] = "Open-Meteo ERA5"
    return rows


def save_days(store: Store, rows: list[dict]) -> int:
    """Insert or replace days by date; returns how many were saved."""
    now = store.now()
    n = 0
    with store.transaction():
        for r in rows:
            old = store.get("weatherDays", r["id"])
            store.put("weatherDays", {**r, "createdAt": old["createdAt"] if old else now, "updatedAt": now})
            n += 1
    return n
