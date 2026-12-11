# Results

Run on 2026-12-11 on a laptop (Intel Core i7-11800H, 16 GB, Windows 11), Python 3.12, `python bench.py --queries
2000` (1 min 48 s including the HTTP test). Data: Inside Airbnb Seattle snapshot dated 2026-09-20; 7,657 listings,
of which 6,525 have a price and coordinates; calendar of 366 days.

Queries: centred within about 1 km of a random real listing; radius 0.5 / 1 / 2 / 3 / 5 km; check-in within 90
days of the snapshot; 1 to 7 nights; 1 to 6 guests; no price cap or a cap of $150 / $250 / $400. Seed 7.

```json
{
  "listings": 6525,
  "calendar_days": 366,
  "queries": 2000,
  "index_build_s": 3.53,
  "identical_results": 2000,
  "median_matches": 37.0,
  "queries_with_no_match": 198,
  "sql": {"p50_ms": 41.953, "p99_ms": 113.881},
  "index": {"p50_ms": 0.158, "p99_ms": 2.851},
  "http_index_engine": {"requests": 2000, "concurrency": 16, "requests_per_s": 378.0, "p50_ms": 39.789, "p99_ms": 82.582}
}
```

"Identical" means the same listing ids in the same order over all matches, not only the top 20. The HTTP numbers
come from one uvicorn worker and a 16-thread client running on the same machine, so they measure the whole stack
on a laptop, not a server. `pytest -q`: 9 passed (each rule checked against both engines on a hand-built
three-listing city, plus a distance sanity check).
