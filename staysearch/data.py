"""Load Inside Airbnb's Seattle snapshot (listings + one year of daily availability) into SQLite."""
from __future__ import annotations

import sqlite3
import urllib.request
from pathlib import Path

import pandas as pd

SNAPSHOT = "https://data.insideairbnb.com/united-states/wa/seattle/2026-09-20/data/"
ROOT = Path(__file__).resolve().parent.parent / "data"


def download(root: Path = ROOT) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name in ("listings.csv.gz", "calendar.csv.gz"):
        if not (root / name).exists():
            print("downloading", SNAPSHOT + name, flush=True)
            urllib.request.urlretrieve(SNAPSHOT + name, root / name)


def build_db(root: Path = ROOT, db_path: Path | None = None) -> Path:
    """listings: one row per bookable listing with a price. calendar: (listing_id, day, available)."""
    download(root)
    db_path = db_path or root / "stays.sqlite"
    if db_path.exists():
        return db_path
    cols = ["id", "name", "latitude", "longitude", "neighbourhood_cleansed", "room_type", "accommodates",
            "price", "review_scores_rating", "number_of_reviews", "minimum_nights", "maximum_nights"]
    li = pd.read_csv(root / "listings.csv.gz", usecols=cols, low_memory=False)
    li["price"] = pd.to_numeric(li["price"].astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")
    li = li.dropna(subset=["price", "latitude", "longitude"])
    li = li.rename(columns={"neighbourhood_cleansed": "neighbourhood", "review_scores_rating": "rating",
                            "number_of_reviews": "reviews"})
    cal = pd.read_csv(root / "calendar.csv.gz", usecols=["listing_id", "date", "available"])
    cal = cal[cal["listing_id"].isin(li["id"])]
    cal["available"] = (cal["available"] == "t").astype(int)
    tmp = db_path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    li.to_sql("listings", con, index=False)
    cal.rename(columns={"date": "day"}).to_sql("calendar", con, index=False, chunksize=100_000)
    con.execute("CREATE INDEX cal_idx ON calendar(listing_id, day)")
    con.commit()
    con.close()
    tmp.replace(db_path)
    return db_path
