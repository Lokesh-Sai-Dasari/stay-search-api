import sqlite3
from datetime import date, timedelta

import pytest

from staysearch.engine import IndexSearch, Query, SqlSearch, haversine_km


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """Three listings around downtown Seattle and a 10-day calendar."""
    p = tmp_path_factory.mktemp("d") / "t.sqlite"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE listings (id INT, name TEXT, latitude REAL, longitude REAL, neighbourhood TEXT, "
                "room_type TEXT, accommodates INT, price REAL, rating REAL, reviews INT, minimum_nights INT, "
                "maximum_nights INT)")
    con.executemany("INSERT INTO listings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (1, "near", 47.6062, -122.3321, "Downtown", "Entire home/apt", 4, 200, 4.9, 50, 1, 30),
        (2, "cheap", 47.6100, -122.3300, "Downtown", "Private room", 2, 80, 4.5, 10, 2, 30),
        (3, "far", 47.7000, -122.3000, "Northgate", "Entire home/apt", 6, 150, None, 0, 1, 30),
    ])
    con.execute("CREATE TABLE calendar (listing_id INT, day TEXT, available INT)")
    d0 = date(2026, 10, 1)
    for lid in (1, 2, 3):
        for k in range(10):
            busy = lid == 1 and k == 3  # listing 1 is booked on Oct 4
            con.execute("INSERT INTO calendar VALUES (?,?,?)", (lid, (d0 + timedelta(days=k)).isoformat(), int(not busy)))
    con.commit(); con.close()
    return p


@pytest.fixture(params=["sql", "index"])
def engine(request, db):
    return SqlSearch(db) if request.param == "sql" else IndexSearch(db)


def ids(res):
    return [r["id"] for r in res]


def test_radius(engine):
    assert ids(engine.search(Query(47.6062, -122.3321, 2, "2026-10-01", 2))) == [1, 2]
    assert ids(engine.search(Query(47.6062, -122.3321, 20, "2026-10-01", 2))) == [1, 2, 3]


def test_booked_night_excludes_listing(engine):
    assert 1 not in ids(engine.search(Query(47.6062, -122.3321, 20, "2026-10-03", 2)))


def test_guests_price_and_minimum_stay(engine):
    assert ids(engine.search(Query(47.6062, -122.3321, 20, "2026-10-01", 2, guests=5))) == [3]
    assert ids(engine.search(Query(47.6062, -122.3321, 20, "2026-10-01", 2, max_price=100))) == [2]
    assert 2 not in ids(engine.search(Query(47.6062, -122.3321, 20, "2026-10-01", 1)))  # 2-night minimum


def test_dates_outside_calendar_match_nothing(engine):
    assert engine.search(Query(47.6062, -122.3321, 20, "2026-10-09", 5)) == []


def test_haversine():
    assert abs(haversine_km(47.6062, -122.3321, 45.5152, -122.6784) - 233.4) < 1.0  # Seattle-Portland
