# Deribit Index Prices

**English** · [Русский](README.ru.md)

[![Build, test and publish](https://github.com/Basselalshayeb2/deribit-index-prices/actions/workflows/ci.yml/badge.svg)](https://github.com/Basselalshayeb2/deribit-index-prices/actions/workflows/ci.yml)

A Python service that collects the Deribit `btc_usd` and `eth_usd` index prices every minute, stores snapshots in PostgreSQL, and serves the saved data through FastAPI.

## Quick start

Requires Docker and Compose v2. Copy `.env.example` to `.env` (`cp .env.example .env` on Linux/macOS or `Copy-Item .env.example .env` in PowerShell), then run:

```bash
docker compose up -d --build --wait
docker compose logs -f app
```

Open [Swagger UI](http://localhost:8000/docs) or use the [OpenAPI schema](http://localhost:8000/openapi.json). The first collection is scheduled for the next UTC minute. The worker logs how many observations it saved. `docker compose down` stops the services and retains the PostgreSQL data volume.

The [deployment guide](docs/deployment.md) covers running the published image, pinning a version, and updating the service on a Docker host.

## API

Every endpoint requires `ticker=btc_usd` or `ticker=eth_usd`. Prices are decimal strings in USD and `timestamp` is the snapshot receipt time in Unix seconds.

| Endpoint | Additional query parameters | Response |
| --- | --- | --- |
| `GET /prices` | Optional `limit` (1–500, default 100) and `before` (exclusive Unix timestamp) | `{items, next_cursor}`, newest first |
| `GET /prices/latest` | None | Last saved observation, or HTTP 404 if history is empty |
| `GET /prices/by-date` | Required `date` in `YYYY-MM-DD` format | Array of observations for that UTC day, newest first |

```bash
curl -fsS 'http://localhost:8000/prices?ticker=btc_usd&limit=1'
curl -fsS 'http://localhost:8000/prices/latest?ticker=eth_usd'
curl -fsS 'http://localhost:8000/prices/by-date?ticker=btc_usd&date=2026-12-01'
```

A history response can look like this:

```json
{
  "items": [{"ticker": "btc_usd", "price": "61235.91", "timestamp": 1796124720}],
  "next_cursor": 1796124720
}
```

Pass `next_cursor` as `before` with the same ticker to fetch older rows. A null cursor marks the final page. Empty history returns `{"items":[],"next_cursor":null}`. A date with no observations returns an empty array. Missing or invalid query parameters return HTTP 422. Database connection failures return HTTP 503.

## Design decisions

- **Two containers.** The app container runs FastAPI, a Celery worker, and Celery Beat. PostgreSQL stores prices and serves as Celery's broker via Kombu's SQLAlchemy transport. The SQL transport polls the database and has limited worker monitoring. Run one app instance with this topology.
- **Repository and adapter patterns.** `app/service.py` depends on protocols in `app/domain.py`. The Deribit adapter and PostgreSQL repository provide the implementations. Tests can inject a fake source, clock, or repository.
- **Atomic snapshots.** aiohttp fetches both USD indices concurrently with a request timeout. The worker writes both prices in a single transaction and retries once on a transient upstream or database error. PostgreSQL enforces one observation per ticker per receipt minute. Prolonged outages can leave gaps.
- **Bounded reads.** The history query uses the ticker/timestamp index and fetches at most `limit + 1` rows to determine whether another page exists. Date filtering uses a half-open UTC day.
- **Schema setup.** The app creates its initial schema at startup. Future schema changes will require versioned migrations.

## Tests

With Python 3.12 and an activated virtual environment:

```bash
python -m pip install -r requirements/dev.txt
ruff check app tests
python -m pytest -q
```

Tests cover query validation, pagination, UTC boundaries, and Deribit response handling. GitHub Actions also builds the Docker image and smoke-tests FastAPI against a fresh PostgreSQL instance.

Upstream API reference: [Deribit index price endpoint](https://docs.deribit.com/api-reference/market-data/public-get_index_price).
