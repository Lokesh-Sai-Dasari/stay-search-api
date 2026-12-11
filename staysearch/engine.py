"""Two search engines with exactly the same rules, so their answers can be compared:

- SqlSearch: the first version anyone writes. Filter listings in SQL, count free nights per listing with a
  correlated subquery on the calendar table, then compute distances in Python.
- IndexSearch: everything in memory. A grid over the map finds nearby listings without looking at the rest, and
  each listing's year of availability is one row of a boolean matrix, so "free every night of this stay" is a
  single slice-and-check.
"""
from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np

EARTH_KM = 6371.0
CELL_DEG = 0.01  # about 1.1 km north-south


@dataclass(frozen=True)
class Query:
    lat: float
    lon: float
    radius_km: float
    checkin: str  # YYYY-MM-DD
    nights: int
    guests: int = 1
    max_price: float | None = None
    limit: int = 20


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


def rank(rows: list[dict], q: Query) -> list[dict]:
    """Shared ranking: mostly guest rating, partly closeness; ties broken by id."""
    for r in rows:
        rating = r["rating"] if r["rating"] is not None and not math.isnan(r["rating"]) else 3.5
        r["score"] = round(0.7 * rating / 5 + 0.3 * (1 - r["distance_km"] / q.radius_km), 9)
    rows.sort(key=lambda r: (-r["score"], r["id"]))
    return rows


FIELDS = ["id", "name", "latitude", "longitude", "neighbourhood", "room_type", "accommodates", "price", "rating",
          "reviews", "minimum_nights", "maximum_nights"]


class SqlSearch:
    def __init__(self, db: Path):
        self.con = sqlite3.connect(db, check_same_thread=False)

    def search(self, q: Query, all_matches: bool = False) -> list[dict]:
        last = (date.fromisoformat(q.checkin) + timedelta(days=q.nights - 1)).isoformat()
        sql = f"""SELECT {', '.join(FIELDS)},
                    (SELECT COUNT(*) FROM calendar c WHERE c.listing_id = l.id AND c.day BETWEEN ? AND ?
                       AND c.available = 1) AS free
                  FROM listings l
                  WHERE accommodates >= ? AND minimum_nights <= ? AND maximum_nights >= ? AND price <= ?"""
        cur = self.con.execute(sql, (q.checkin, last, q.guests, q.nights, q.nights,
                                     q.max_price if q.max_price is not None else 1e12))
        out = []
        for row in cur:
            r = dict(zip(FIELDS + ["free"], row))
            if r["free"] != q.nights:
                continue
            d = float(haversine_km(q.lat, q.lon, r["latitude"], r["longitude"]))
            if d <= q.radius_km:
                r["distance_km"] = d
                del r["free"]
                out.append(r)
        out = rank(out, q)
        return out if all_matches else out[: q.limit]


class IndexSearch:
    def __init__(self, db: Path):
        con = sqlite3.connect(db)
        rows = con.execute(f"SELECT {', '.join(FIELDS)} FROM listings ORDER BY id").fetchall()
        self.rows = [dict(zip(FIELDS, r)) for r in rows]
        cols = list(zip(*rows))
        self.id = np.array(cols[0])
        self.lat, self.lon = np.array(cols[2], float), np.array(cols[3], float)
        self.guests, self.price = np.array(cols[6]), np.array(cols[7], float)
        self.min_n, self.max_n = np.array(cols[10], float), np.array(cols[11], float)
        days = [d for (d,) in con.execute("SELECT DISTINCT day FROM calendar ORDER BY day")]
        self.day0 = date.fromisoformat(days[0])
        self.n_days = (date.fromisoformat(days[-1]) - self.day0).days + 1
        pos = {lid: i for i, lid in enumerate(self.id)}
        self.free = np.zeros((len(self.id), self.n_days), dtype=bool)  # missing days stay "not free"
        for lid, day, avail in con.execute("SELECT listing_id, day, available FROM calendar WHERE available = 1"):
            self.free[pos[lid], (date.fromisoformat(day) - self.day0).days] = True
        con.close()
        self.grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, (la, lo) in enumerate(zip(self.lat, self.lon)):
            self.grid[(math.floor(la / CELL_DEG), math.floor(lo / CELL_DEG))].append(i)
        self.grid = {k: np.array(v) for k, v in self.grid.items()}

    def _nearby(self, q: Query) -> np.ndarray:
        dlat = q.radius_km / 111.0
        dlon = q.radius_km / (111.0 * max(0.1, math.cos(math.radians(q.lat))))
        cells = [self.grid.get((a, b)) for a in range(math.floor((q.lat - dlat) / CELL_DEG),
                                                       math.floor((q.lat + dlat) / CELL_DEG) + 1)
                 for b in range(math.floor((q.lon - dlon) / CELL_DEG), math.floor((q.lon + dlon) / CELL_DEG) + 1)]
        cells = [c for c in cells if c is not None]
        return np.concatenate(cells) if cells else np.empty(0, dtype=int)

    def search(self, q: Query, all_matches: bool = False) -> list[dict]:
        idx = self._nearby(q)
        if idx.size == 0:
            return []
        start = (date.fromisoformat(q.checkin) - self.day0).days
        if start < 0 or start + q.nights > self.n_days:
            return []  # outside the calendar: nothing is known to be free
        max_price = q.max_price if q.max_price is not None else 1e12
        keep = ((self.guests[idx] >= q.guests) & (self.price[idx] <= max_price)
                & (self.min_n[idx] <= q.nights) & (self.max_n[idx] >= q.nights))
        idx = idx[keep]
        idx = idx[self.free[idx, start:start + q.nights].all(axis=1)]
        d = haversine_km(q.lat, q.lon, self.lat[idx], self.lon[idx])
        out = []
        for i, dist in zip(idx[d <= q.radius_km], d[d <= q.radius_km]):
            r = dict(self.rows[i])
            r["distance_km"] = float(dist)
            out.append(r)
        out = rank(out, q)
        return out if all_matches else out[: q.limit]
