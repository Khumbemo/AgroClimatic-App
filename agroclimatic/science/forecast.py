"""
Stock forecasts from nursery records.

- Live seedlings of a batch = germinated (sum of counts) − deaths (sum of mortality records).
- Survival ahead assumes the recent death rate continues: a constant daily hazard
  h = −ln(1 − D/N₀)/T from the D deaths in the last T days among N₀ = live + D seedlings, so
  N(t) = N · e^(−ht).
- Days to a target height assume the latest relative growth rate r = (ln H₂ − ln H₁)/Δt continues:
  t = ln(H*/H₂)/r. RGR usually falls as seedlings grow (Hunt 1982), so this is an early estimate.
- Seed: seeds per kg = 10⁶ / thousand-seed weight (g); use per year from batches sown from the lot;
  seeds needed = target / (germination fraction × survival fraction).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from .calculations import days_after_sowing


@dataclass
class BatchStock:
    batch_id: str
    germinated: int | None
    deaths: int
    live: int | None
    daily_hazard: float | None
    """Recent daily mortality hazard; None when it cannot be estimated."""

    def projected(self, days: int) -> int | None:
        if self.live is None:
            return None
        return round(self.live * math.exp(-(self.daily_hazard or 0.0) * days))


def batch_stock(batch: dict, counts: list[dict], deaths: list[dict], today: str, window: int = 30) -> BatchStock:
    mine = [c for c in counts if c.get("batchId") == batch["id"]]
    dead = [d for d in deaths if d.get("batchId") == batch["id"]]
    n_dead = sum(d["count"] for d in dead)
    if not mine:
        return BatchStock(batch["id"], None, n_dead, None, None)
    germ = sum(c["count"] for c in mine)
    live = max(0, germ - n_dead)
    recent = sum(d["count"] for d in dead if 0 <= days_after_sowing(today, d["date"]) < window)
    start = live + recent
    hazard = -math.log(1 - recent / start) / window if live > 0 else None
    return BatchStock(batch["id"], germ, n_dead, live, hazard)


@dataclass
class ReadyEstimate:
    height: float
    on: str
    rgr: float
    days: int | None
    """Days from the last measurement to the target; 0 = already reached; None = not growing."""
    date: str | None


def ready_estimate(growth: list[dict], target_cm: float) -> ReadyEstimate | None:
    """From the last two growth measurements of a batch (by date)."""
    g = sorted(growth, key=lambda x: x["date"])
    if len(g) < 2:
        return None
    a, b = g[-2], g[-1]
    dt = days_after_sowing(b["date"], a["date"])
    if dt <= 0:
        return None
    rgr = (math.log(b["avgHeightCm"]) - math.log(a["avgHeightCm"])) / dt
    if b["avgHeightCm"] >= target_cm:
        return ReadyEstimate(b["avgHeightCm"], b["date"], rgr, 0, b["date"])
    if rgr <= 0:
        return ReadyEstimate(b["avgHeightCm"], b["date"], rgr, None, None)
    days = math.ceil(math.log(target_cm / b["avgHeightCm"]) / rgr)
    return ReadyEstimate(
        b["avgHeightCm"], b["date"], rgr, days, (date.fromisoformat(b["date"]) + timedelta(days=days)).isoformat()
    )


@dataclass
class LotOutlook:
    lot_id: str
    stock_kg: float | None
    seeds_in_stock: int | None
    used_kg_year: float | None
    months_left: float | None
    germination: float | None
    """Fraction of seeds sown that germinated in this lot's batches (else viability)."""
    germination_source: str
    survival: float | None
    """Fraction of germinants still alive in this lot's batches."""

    def seeds_needed(self, seedlings: int) -> int | None:
        if not self.germination:
            return None
        return math.ceil(seedlings / (self.germination * (self.survival or 1.0)))


def lot_outlook(lot: dict, batches: list[dict], counts: list[dict], deaths: list[dict], today: str) -> LotOutlook:
    tsw = lot.get("thousandSeedWeightG")
    stock = lot.get("stockKg")
    seeds_in_stock = round(stock * 1e6 / tsw) if stock is not None and tsw else None
    mine = [b for b in batches if b.get("seedLotId") == lot["id"]]
    used = None
    if tsw:
        year = [b for b in mine if b.get("sowingDate") and 0 <= days_after_sowing(today, b["sowingDate"]) < 365]
        used = sum((b.get("seedsSown") or 0) * tsw / 1e6 for b in year)
    months = stock / (used / 12) if stock is not None and used else None
    sown = germ = dead = used_batches = 0
    for b in mine:
        c = [x["count"] for x in counts if x.get("batchId") == b["id"]]
        if c and b.get("seedsSown"):
            used_batches += 1
            sown += b["seedsSown"]
            germ += sum(c)
            dead += sum(d["count"] for d in deaths if d.get("batchId") == b["id"])
    if sown:
        g, src = germ / sown, f"{used_batches} batch{'es' if used_batches > 1 else ''} of this lot"
    elif lot.get("viabilityPct") is not None:
        g, src = lot["viabilityPct"] / 100, "viability test"
    else:
        g, src = None, "no data"
    surv = max(0.0, (germ - dead) / germ) if germ else None
    return LotOutlook(lot["id"], stock, seeds_in_stock, used, months, g, src, surv)
