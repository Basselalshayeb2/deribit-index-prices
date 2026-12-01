import asyncio
import json
from decimal import Decimal, InvalidOperation
from functools import partial

import aiohttp

from app.domain import Ticker


class DeribitError(Exception):
    """The exchange did not return a usable snapshot."""


class DeribitClient:
    # Configure the public endpoint and bound each request's duration.
    def __init__(self, base_url: str, timeout: float) -> None:
        self.url = base_url.rstrip("/") + "/public/get_index_price"
        self.timeout = aiohttp.ClientTimeout(total=timeout)

    # Fetch both indices over one session before accepting a snapshot.
    async def fetch(self) -> dict[Ticker, Decimal]:
        async with aiohttp.ClientSession(timeout=self.timeout) as session:
            results = await asyncio.gather(
                *(self._fetch_price(session, ticker) for ticker in Ticker),
                return_exceptions=True,
            )
        prices = {}
        for ticker, result in zip(Ticker, results, strict=True):
            if isinstance(result, BaseException):
                raise result
            prices[ticker] = result
        return prices

    # Read the JSON-RPC result and reject unusable prices.
    async def _fetch_price(self, session: aiohttp.ClientSession, ticker: Ticker) -> Decimal:
        try:
            async with session.get(self.url, params={"index_name": ticker.value}) as response:
                response.raise_for_status()
                payload = await response.json(loads=partial(json.loads, parse_float=Decimal))
            if payload["jsonrpc"] != "2.0" or "error" in payload:
                raise DeribitError(f"Deribit returned a JSON-RPC error for {ticker}")
            raw_price = payload["result"]["index_price"]
            if type(raw_price) not in (int, Decimal):
                raise ValueError("Expected a JSON number")
            price = Decimal(raw_price)
            if not price.is_finite() or price <= 0:
                raise ValueError("Expected a finite positive price")
            return price
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError,
                InvalidOperation) as exc:
            raise DeribitError(f"Cannot read price for {ticker}: {type(exc).__name__}") from exc
