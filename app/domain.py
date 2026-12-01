from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Protocol


class Ticker(StrEnum):
    BTC_USD = "btc_usd"
    ETH_USD = "eth_usd"


@dataclass(frozen=True, slots=True)
class Price:
    ticker: Ticker
    price: Decimal
    timestamp: int


class PriceSource(Protocol):
    # Fetch a snapshot for all supported indices.
    async def fetch(self) -> dict[Ticker, Decimal]: ...


class PriceWriter(Protocol):
    # Persist a snapshot in one transaction.
    def save(self, prices: list[Price]) -> int: ...


class PriceReader(Protocol):
    # Return matching observations newest first.
    def list_prices(
        self, ticker: Ticker, *, start: int | None = None,
        end: int | None = None, limit: int | None = None,
    ) -> list[Price]: ...
