# Stay Search API

A small search service for places to stay: "show me rooms within 2 km of here, free for these 3 nights, for 2
guests, under $250 a night". It runs on Inside Airbnb's public snapshot of Seattle (September 2026): 6,525
priced listings and a year of day-by-day availability for each of them.

## What is inside

- `staysearch/data.py` downloads the snapshot and loads it into SQLite (listings, plus one row per listing per
  day for availability).
- `staysearch/engine.py` has two search engines that follow the exact same rules (distance, guests, price, the
  listing's minimum and maximum stay, free on every night of the trip) and the same ranking (mostly guest rating,
  partly closeness):
  - **SqlSearch**, the version you write first: filter in SQL and count free nights per listing with a subquery.
  - **IndexSearch**, built for speed: a grid over the map finds nearby listings without touching the rest, and
    each listing's year of availability is one row of a true/false table, so "free every night" is one slice.
- `staysearch/api.py` serves it over HTTP with FastAPI: `GET /search`, `GET /listings/{id}`, `GET /health`,
  with input validation on every parameter and the total price of the stay in each result.
- `bench.py` sends both engines the same 2,000 realistic random trips, checks they return the same listings in
  the same order, times them, then load-tests the running API.

## Run it

```bash
pip install -r requirements.txt
pytest -q                              # 9 tests on a tiny hand-made city, run against both engines
python bench.py --smoke                # downloads ~12 MB, builds the database, 50 queries
python bench.py --queries 2000         # full comparison + HTTP load test
uvicorn staysearch.api:app             # then open http://127.0.0.1:8000/docs
```

## Results (2,000 random trips, one laptop)

| | Median | 99th percentile |
|---|---|---|
| SqlSearch | 42 ms | 114 ms |
| IndexSearch | **0.16 ms** | **2.9 ms** |

Both engines returned identical results for all 2,000 trips (median 37 matching listings; 198 trips had no
match). The index takes 3.5 s to build at start-up. Through HTTP, with 16 concurrent clients on the same laptop,
one server process handled 378 requests per second at 40 ms median; at that point the web layer, not the search,
is the cost. Details in [RESULTS.md](RESULTS.md).

Built with AI pair-programming (Claude Code); I reviewed and ran it.
