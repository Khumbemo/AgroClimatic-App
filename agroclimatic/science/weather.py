"""
Quantities derived from daily outdoor weather.

- Vapour pressure deficit by FAO-56 (Allen et al. 1998): es = [e°(Tmax) + e°(Tmin)] / 2 (eq. 12),
  ea = RHmean / 100 · es (eq. 19), e°(T) = 0.6108 exp(17.27 T / (T + 237.3)) kPa (eq. 11).
  Averaging e° at Tmax and Tmin avoids the underestimate from using the mean temperature alone.
- Daily light integral from global shortwave radiation: PAR ≈ 45 % of shortwave energy and
  4.57 µmol J⁻¹ for sunlight (McCree 1972), so DLI ≈ 2.06 × Rs (MJ m⁻² d⁻¹). Outdoors only; a
  greenhouse cover and shade cloth transmit a fraction of this.
- Growing degree days by the simple average method, max(0, (Tmax + Tmin)/2 − Tbase).
- Water balance as rain − ET₀ (FAO-56 reference evapotranspiration, from Open-Meteo).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

PAR_FRACTION = 0.45
PHOTONS_PER_J = 4.57  # µmol J⁻¹ for sunlight PAR
DLI_PER_MJ = PAR_FRACTION * PHOTONS_PER_J  # mol m⁻² d⁻¹ per MJ m⁻² d⁻¹ of shortwave

# Alert thresholds (°C, mm, km/h). Frost: an air minimum near 2 °C often means ground frost on clear
# nights, because exposed surfaces cool several degrees below screen-height air temperature.
FROST_AIR = 0.0
FROST_GROUND = 2.0
HEAT = 35.0
HEAVY_RAIN = 64.5  # India Meteorological Department "heavy rain" lower limit for 24 h
STRONG_WIND = 50.0


def sat_vp(t: float) -> float:
    """Saturation vapour pressure (kPa) at t °C, FAO-56 eq. 11."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def daily_vpd(t_min: float, t_max: float, rh_mean: float) -> float:
    es = (sat_vp(t_max) + sat_vp(t_min)) / 2
    return es - rh_mean / 100 * es


def dli_from_radiation(mj: float) -> float:
    return mj * DLI_PER_MJ


def gdd(t_min: float, t_max: float, base: float = 10.0) -> float:
    return max(0.0, (t_min + t_max) / 2 - base)


@dataclass
class WeatherAlert:
    level: str  # "critical" or "warn"
    text: str


def alerts(days: list[dict], today: str) -> list[WeatherAlert]:
    """Alerts for today and the forecast days ahead."""
    ahead = sorted((d for d in days if d["date"] >= today), key=lambda d: d["date"])
    out: list[WeatherAlert] = []

    def when(rows):
        return ", ".join(r["date"][5:] for r in rows)

    frost = [d for d in ahead if d["tempMin"] <= FROST_AIR]
    near = [d for d in ahead if FROST_AIR < d["tempMin"] <= FROST_GROUND]
    if frost:
        out.append(
            WeatherAlert(
                "critical",
                f"Frost forecast ({when(frost)}; low {min(d['tempMin'] for d in frost):.1f} °C): cover or move "
                "tender seedlings",
            )
        )
    if near:
        out.append(WeatherAlert("warn", f"Ground frost possible ({when(near)}; air low near 2 °C)"))
    hot = [d for d in ahead if d["tempMax"] >= HEAT]
    if hot:
        out.append(
            WeatherAlert(
                "warn",
                f"Heat forecast ({when(hot)}; high {max(d['tempMax'] for d in hot):.1f} °C): shade and extra irrigation",
            )
        )
    wet = [d for d in ahead if (d.get("precipitation") or 0) >= HEAVY_RAIN]
    if wet:
        out.append(
            WeatherAlert(
                "warn",
                f"Heavy rain forecast ({when(wet)}; up to {max(d['precipitation'] for d in wet):.0f} mm): check "
                "drainage and hold irrigation",
            )
        )
    windy = [d for d in ahead if (d.get("windMax") or 0) >= STRONG_WIND]
    if windy:
        out.append(WeatherAlert("warn", f"Strong wind forecast ({when(windy)}): secure shade cloth and covers"))
    return out


def water_balance(days: list[dict], end: str, n: int = 7) -> tuple[float, float, int] | None:
    """(rain, ET₀, days used) over the n observed days up to and including `end`."""
    past = sorted((d for d in days if d["date"] <= end and not d.get("forecast")), key=lambda d: d["date"])[-n:]
    past = [d for d in past if d.get("precipitation") is not None and d.get("et0") is not None]
    if not past:
        return None
    return sum(d["precipitation"] for d in past), sum(d["et0"] for d in past), len(past)
