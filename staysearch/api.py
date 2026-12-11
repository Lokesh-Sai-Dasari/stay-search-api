"""HTTP API: GET /search, GET /listings/{id}, GET /health. Engine is picked with STAY_ENGINE=index|sql."""
from __future__ import annotations

import os
from datetime import date

from fastapi import FastAPI, HTTPException, Query as Q

from .data import build_db
from .engine import IndexSearch, Query, SqlSearch

app = FastAPI(title="Stay search")
_db = build_db()
engine = IndexSearch(_db) if os.environ.get("STAY_ENGINE", "index") == "index" else SqlSearch(_db)
by_id = {r["id"]: r for r in IndexSearch(_db).rows} if isinstance(engine, SqlSearch) else {r["id"]: r for r in engine.rows}


@app.get("/health")
def health():
    return {"ok": True, "engine": type(engine).__name__, "listings": len(by_id)}


@app.get("/search")
def search(lat: float = Q(..., ge=-90, le=90), lon: float = Q(..., ge=-180, le=180),
           checkin: date = Q(...), nights: int = Q(..., ge=1, le=60), radius_km: float = Q(2.0, gt=0, le=50),
           guests: int = Q(1, ge=1, le=16), max_price: float | None = Q(None, gt=0), limit: int = Q(20, ge=1, le=100)):
    q = Query(lat, lon, radius_km, checkin.isoformat(), nights, guests, max_price, limit)
    results = engine.search(q)
    return {"count": len(results), "results": [
        {k: r[k] for k in ("id", "name", "neighbourhood", "room_type", "accommodates", "price", "rating")}
        | {"distance_km": round(r["distance_km"], 3), "total_price": round(r["price"] * nights, 2)}
        for r in results]}


@app.get("/listings/{listing_id}")
def listing(listing_id: int):
    if listing_id not in by_id:
        raise HTTPException(404, "no such listing")
    return by_id[listing_id]
