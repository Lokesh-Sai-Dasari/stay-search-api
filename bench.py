"""Compare the two engines on the same random queries: identical answers, and how fast.

  python bench.py --smoke          # 50 queries
  python bench.py --queries 2000   # full run, plus an HTTP load test against the API
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from staysearch.data import build_db
from staysearch.engine import IndexSearch, Query, SqlSearch


def random_queries(ix: IndexSearch, n: int, seed: int = 7) -> list[Query]:
    """Realistic trips: centred near a real listing, 0.5-5 km radius, 1-7 nights in the next 90 days."""
    rng = random.Random(seed)
    qs = []
    for _ in range(n):
        i = rng.randrange(len(ix.rows))
        start = ix.day0 + timedelta(days=rng.randrange(0, 90))
        qs.append(Query(lat=float(ix.lat[i]) + rng.uniform(-0.01, 0.01), lon=float(ix.lon[i]) + rng.uniform(-0.01, 0.01),
                        radius_km=rng.choice([0.5, 1, 2, 3, 5]), checkin=start.isoformat(),
                        nights=rng.randint(1, 7), guests=rng.choice([1, 2, 2, 2, 3, 4, 6]),
                        max_price=rng.choice([None, None, 150, 250, 400])))
    return qs


def timed(engine, qs):
    lat, res = [], []
    for q in qs:
        t = time.perf_counter()
        res.append(engine.search(q, all_matches=True))
        lat.append((time.perf_counter() - t) * 1000)
    return lat, res


def pct(v, p):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(p / 100 * len(v)))], 3)


def http_load(qs, workers=16, port=8765):
    import httpx
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "staysearch.api:app", "--port", str(port),
                             "--log-level", "warning"])
    try:
        for _ in range(120):
            try:
                httpx.get(f"http://127.0.0.1:{port}/health", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30)

        def one(q):
            p = {"lat": q.lat, "lon": q.lon, "radius_km": q.radius_km, "checkin": q.checkin, "nights": q.nights,
                 "guests": q.guests}
            if q.max_price:
                p["max_price"] = q.max_price
            t = time.perf_counter()
            r = client.get("/search", params=p)
            r.raise_for_status()
            return (time.perf_counter() - t) * 1000

        t0 = time.perf_counter()
        with ThreadPoolExecutor(workers) as ex:
            lat = list(ex.map(one, qs))
        wall = time.perf_counter() - t0
        return {"requests": len(qs), "concurrency": workers, "requests_per_s": round(len(qs) / wall, 1),
                "p50_ms": pct(lat, 50), "p99_ms": pct(lat, 99)}
    finally:
        proc.terminate()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=int, default=2000)
    ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args(argv)
    n = 50 if a.smoke else a.queries
    db = build_db()
    t = time.perf_counter()
    ix = IndexSearch(db)
    build_s = time.perf_counter() - t
    sq = SqlSearch(db)
    qs = random_queries(ix, n)
    lat_sql, res_sql = timed(sq, qs)
    lat_ix, res_ix = timed(ix, qs)
    same = sum(1 for a_, b_ in zip(res_sql, res_ix) if [r["id"] for r in a_] == [r["id"] for r in b_])
    sizes = [len(r) for r in res_ix]
    out = {"listings": len(ix.rows), "calendar_days": ix.n_days, "queries": n, "index_build_s": round(build_s, 2),
           "identical_results": same, "median_matches": statistics.median(sizes),
           "queries_with_no_match": sum(1 for s in sizes if s == 0),
           "sql": {"p50_ms": pct(lat_sql, 50), "p99_ms": pct(lat_sql, 99)},
           "index": {"p50_ms": pct(lat_ix, 50), "p99_ms": pct(lat_ix, 99)}}
    if not a.smoke:
        out["http_index_engine"] = http_load(qs)
    Path("out").mkdir(exist_ok=True)
    Path("out/bench.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
