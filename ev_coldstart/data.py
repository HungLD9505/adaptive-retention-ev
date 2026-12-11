"""Load hourly series, apply the exclusion rule, split stations and build calendars (#139 §4)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

HOURS = 24

# Spans and cut dates from #139 §4. T0 is the dataset midpoint.
DATASETS = {
    "urbanev": {"start": date(2022, 9, 1), "days": 181, "t0": date(2022, 12, 1)},
    "charged": {"start": date(2023, 4, 1), "days": 183, "t0": date(2023, 7, 1)},
}
# Public-holiday calendar per city: (country, subdivision).
CITY_HOLIDAYS = {
    "SZH": ("CN", None),
    "AMS": ("NL", None),
    "JHB": ("ZA", None),
    "LOA": ("US", "CA"),
    "MEL": ("AU", "VIC"),
    "SPO": ("BR", "SP"),
}
EXCLUSION_ORDER = ("no_valid", "constant", "duplicate", "no_eval_cells", "zero_naive_mae")


@dataclass
class Panel:
    """Hourly energy for one dataset: values[s, d, h] in kWh, NaN when missing."""

    dataset: str
    cities: np.ndarray
    entities: np.ndarray
    values: np.ndarray
    start: date
    t0_index: int

    @property
    def keys(self) -> list[str]:
        return [f"{self.dataset}|{c}|{e}" for c, e in zip(self.cities, self.entities)]

    def subset(self, mask: np.ndarray) -> Panel:
        return Panel(
            self.dataset,
            self.cities[mask],
            self.entities[mask],
            self.values[mask],
            self.start,
            self.t0_index,
        )


def cohort_membership(
    panel: Panel, salt: str, forced: set[str], frozen: dict[str, str] | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Return exclusions and roles, optionally reading a previously frozen assignment."""
    if frozen is None:
        return exclusion_reasons(panel), assign_roles(panel.keys, salt, forced)
    keys = panel.keys
    if frozen.keys() != set(keys):
        raise ValueError(f"{panel.dataset}: frozen cohort does not match the hourly station IDs")
    allowed = {"source", "dev", "final", *EXCLUSION_ORDER}
    if not set(frozen.values()) <= allowed or any(
        frozen[key] in {"dev", "final"} for key in forced & frozen.keys()
    ):
        raise ValueError(f"{panel.dataset}: invalid station status in the frozen cohort")
    statuses = np.array([frozen[key] for key in keys])
    excluded = np.isin(statuses, EXCLUSION_ORDER)
    return np.where(excluded, statuses, ""), np.where(excluded, "", statuses)


def read_hourly_csv(path: Path, dataset: str) -> Panel:
    """Read one processed hourly.csv (#16/#17 format) into a station x day x hour panel."""
    import pandas as pd

    spec = DATASETS[dataset]
    frame = pd.read_csv(
        path,
        usecols=["city_id", "entity_id", "timestamp", "energy_kwh", "file_valid_mask"],
        dtype={"city_id": str, "entity_id": str, "timestamp": str},
    )
    # Timestamps are local clock time; UrbanEV carries a fixed +08:00 suffix, CHARGED none.
    stamps = pd.to_datetime(frame["timestamp"].str.slice(0, 13), format="%Y-%m-%dT%H")
    hour_index = ((stamps - pd.Timestamp(spec["start"])) // pd.Timedelta(hours=1)).to_numpy()
    total_hours = spec["days"] * HOURS
    inside = (hour_index >= 0) & (hour_index < total_hours)
    frame, hour_index = frame[inside], hour_index[inside]
    keys = frame["city_id"] + "|" + frame["entity_id"]
    codes, uniques = pd.factorize(keys, sort=True)
    values = np.full((len(uniques), total_hours), np.nan, dtype=np.float32)
    energy = frame["energy_kwh"].to_numpy(dtype=np.float64)
    valid = frame["file_valid_mask"].to_numpy() == 1
    values[codes[valid], hour_index[valid]] = energy[valid]
    cities = np.array([u.split("|", 1)[0] for u in uniques])
    entities = np.array([u.split("|", 1)[1] for u in uniques])
    t0_index = (spec["t0"] - spec["start"]).days
    return Panel(
        dataset,
        cities,
        entities,
        values.reshape(len(uniques), spec["days"], HOURS),
        spec["start"],
        t0_index,
    )


def concat_panels(panels: list[Panel]) -> Panel:
    first = panels[0]
    return Panel(
        first.dataset,
        np.concatenate([p.cities for p in panels]),
        np.concatenate([p.entities for p in panels]),
        np.concatenate([p.values for p in panels]),
        first.start,
        first.t0_index,
    )


def exclusion_reasons(panel: Panel, *, exact_duplicates: bool = False) -> np.ndarray:
    """First matching exclusion reason per station, or '' if kept (#139 §4)."""
    values = panel.values.reshape(len(panel.keys), -1)
    reasons = np.array([""] * len(values), dtype=object)
    has_valid = np.isfinite(values).any(axis=1)
    reasons[~has_valid] = "no_valid"
    with np.errstate(all="ignore"):
        constant = has_valid & (np.nanmax(values, axis=1) == np.nanmin(values, axis=1))
    reasons[(reasons == "") & constant] = "constant"

    seen: dict[str, int] = {}
    for index in np.argsort(panel.keys):
        if reasons[index]:
            continue
        series = values[index]
        if exact_duplicates:
            valid = np.isfinite(series)
            normalized = np.where(valid & (series != 0), series, np.float32(0))
            identity = valid.tobytes() + normalized.tobytes()
        else:
            identity = np.nan_to_num(series, nan=-1.0).round(6).tobytes()
        digest = hashlib.sha256(identity).hexdigest()
        if digest in seen:
            reasons[index] = "duplicate"
        else:
            seen[digest] = index

    t0 = panel.t0_index
    actual = panel.values[:, t0:]
    previous = panel.values[:, t0 - 1 : -1]
    both = np.isfinite(actual) & np.isfinite(previous)
    cells = both.sum(axis=(1, 2))
    error = np.where(both, np.abs(actual - previous), 0.0).sum(axis=(1, 2))
    reasons[(reasons == "") & (cells == 0)] = "no_eval_cells"
    reasons[(reasons == "") & (cells > 0) & (error == 0)] = "zero_naive_mae"
    return reasons


def p95_is_zero_before_t0(panel: Panel) -> np.ndarray:
    """Evidence for replacing P95 scaling: stations whose pre-T0 95th percentile is 0."""
    history = panel.values[:, : panel.t0_index].reshape(len(panel.keys), -1)
    with np.errstate(all="ignore"):
        return np.nanpercentile(history, 95, axis=1) == 0


def unit_hash(key: str, salt: str) -> float:
    digest = hashlib.sha256(f"{salt}|{key}".encode()).hexdigest()
    return int(digest[:15], 16) / 16**15


def assign_roles(keys: list[str], salt: str, forced_source: set[str]) -> np.ndarray:
    """About 60/20/20 source/dev/final by hashed station ID; old-Final stations go to source."""
    roles = []
    for key in keys:
        u = unit_hash(key, salt)
        role = "source" if u < 0.6 else "dev" if u < 0.8 else "final"
        roles.append("source" if key in forced_source else role)
    return np.array(roles)


def holiday_flags(city: str, start: date, days: int) -> np.ndarray:
    import holidays

    country, subdivision = CITY_HOLIDAYS[city]
    years = sorted({(start + timedelta(days=i)).year for i in range(days)})
    calendar = holidays.country_holidays(country, subdiv=subdivision, years=years)
    return np.array(
        [(start + timedelta(days=i)) in calendar for i in range(days)], dtype=np.float32
    )


def calendar_table(city: str, start: date, days: int) -> np.ndarray:
    """Per absolute hour: one-hot hour (24), one-hot weekday (7), holiday flag (1) (#139 eq. 3)."""
    table = np.zeros((days * HOURS, 32), dtype=np.float32)
    hol = holiday_flags(city, start, days)
    for day in range(days):
        weekday = (start + timedelta(days=day)).weekday()
        rows = slice(day * HOURS, (day + 1) * HOURS)
        table[rows, np.arange(HOURS)] = np.eye(HOURS, dtype=np.float32)
        table[rows, HOURS + weekday] = 1.0
        table[rows, 31] = hol[day]
    return table
