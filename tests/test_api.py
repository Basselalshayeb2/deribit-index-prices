from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.domain import Price, Ticker


class MemoryPrices:
    # Preserve the repository's filter and ordering behavior in unit tests.
    def list_prices(self, ticker, *, start=None, end=None, limit=None):
        midnight = int(datetime(2024, 2, 29, tzinfo=timezone.utc).timestamp())
        records = [
            Price(Ticker.BTC_USD, Decimal("100.01"), midnight + 86400),
            Price(Ticker.BTC_USD, Decimal("99.50"), midnight + 86399),
            Price(Ticker.BTC_USD, Decimal("98.00"), midnight),
            Price(Ticker.BTC_USD, Decimal("97.99"), midnight - 1),
        ]
        return [
            item for item in records
            if item.ticker == ticker
            and (start is None or item.timestamp >= start)
            and (end is None or item.timestamp < end)
        ][:limit]


# Build a test API without PostgreSQL or Celery.
@pytest.fixture
def client():
    with TestClient(create_app(MemoryPrices())) as api:
        yield api


# Verify history order and preservation of decimal prices.
def test_all_and_latest(client):
    history = client.get("/prices", params={"ticker": "btc_usd"})
    latest = client.get("/prices/latest", params={"ticker": "btc_usd"})
    assert history.status_code == latest.status_code == 200
    page = history.json()
    assert [row["price"] for row in page["items"]] == ["100.01", "99.50", "98.00", "97.99"]
    assert latest.json() == page["items"][0]
    assert page["next_cursor"] is None


# Follow the exclusive cursor across an exact final page.
def test_history_pagination(client):
    first = client.get("/prices?ticker=btc_usd&limit=2").json()
    assert [row["price"] for row in first["items"]] == ["100.01", "99.50"]
    assert first["next_cursor"] == first["items"][-1]["timestamp"]
    second = client.get("/prices", params={
        "ticker": "btc_usd", "limit": 2, "before": first["next_cursor"],
    }).json()
    assert [row["price"] for row in second["items"]] == ["98.00", "97.99"]
    assert second["next_cursor"] is None


# Enforce the default and maximum page sizes at the repository boundary.
@pytest.mark.parametrize(("query", "limit"), [("", 100), ("&limit=500", 500)])
def test_history_reads_only_one_extra_row(query, limit):
    class BoundedReader:
        # Assert the SQL adapter receives a bounded limit before returning data.
        def list_prices(self, ticker, *, end, limit):
            assert limit == expected
            return [Price(ticker, Decimal("1"), timestamp) for timestamp in range(limit, 0, -1)]

    expected = limit + 1
    with TestClient(create_app(BoundedReader())) as api:
        page = api.get("/prices?ticker=btc_usd" + query).json()
    assert len(page["items"]) == limit
    assert page["next_cursor"] == 2


# Include midnight and exclude the following midnight.
def test_date_filter(client):
    result = client.get("/prices/by-date", params={"ticker": "btc_usd", "date": "2024-02-29"})
    assert result.status_code == 200
    assert [row["price"] for row in result.json()] == ["99.50", "98.00"]


# Distinguish an empty collection from a missing latest resource.
def test_empty_results(client):
    empty_page = {"items": [], "next_cursor": None}
    assert client.get("/prices?ticker=eth_usd").json() == empty_page
    assert client.get("/prices?ticker=btc_usd&before=0").json() == empty_page
    assert client.get("/prices/by-date?ticker=eth_usd&date=2024-02-29").json() == []
    assert client.get("/prices/latest?ticker=eth_usd").status_code == 404


# Validate the required query parameters before querying storage.
@pytest.mark.parametrize("path", [
    "/prices", "/prices/latest", "/prices/by-date?date=2024-02-29",
    "/prices?ticker=", "/prices?ticker=sol_usd", "/prices/latest?ticker=BTC_USD",
    "/prices/by-date?ticker=btc_usd", "/prices/by-date?ticker=btc_usd&date=2023-02-29",
    "/prices/by-date?ticker=btc_usd&date=2024-02-29T00:00:00Z",
    "/prices/by-date?ticker=btc_usd&date=1709164800",
    "/prices?ticker=btc_usd&limit=0", "/prices?ticker=btc_usd&limit=501",
    "/prices?ticker=btc_usd&limit=2.5", "/prices?ticker=btc_usd&before=-1",
    "/prices?ticker=btc_usd&before=abc", "/prices?ticker=btc_usd&before=9223372036854775808",
])
def test_invalid_query(client, path):
    assert client.get(path).status_code == 422


# Ensure the generated contract describes the public validation rules.
def test_openapi_contract(client):
    spec = client.get("/openapi.json").json()
    assert set(spec["paths"]) == {"/prices", "/prices/latest", "/prices/by-date"}
    for methods in spec["paths"].values():
        assert set(methods) == {"get"}
        params = {param["name"]: param for param in methods["get"]["parameters"]}
        assert params["ticker"]["required"]
        assert params["ticker"]["in"] == "query"
    history_params = {p["name"]: p for p in spec["paths"]["/prices"]["get"]["parameters"]}
    assert history_params["limit"]["schema"]["default"] == 100
    assert history_params["limit"]["schema"]["maximum"] == 500
    assert history_params["before"]["required"] is False
    assert client.get("/docs").status_code == 200
