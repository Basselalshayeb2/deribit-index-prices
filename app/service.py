import asyncio
from collections.abc import Callable
from datetime import date
from time import time

from app.domain import Price, PriceReader, PriceSource, PriceWriter, Ticker


class CollectPrices:
    # Inject the exchange client, persistence and clock.
    def __init__(
        self, source: PriceSource, writer: PriceWriter, clock: Callable[[], float] = time,
    ) -> None:
        self.source = source
        self.writer = writer
        self.clock = clock

    # Timestamp a complete snapshot at receipt and save it together.
    def run(self) -> int:
        prices = asyncio.run(self.source.fetch())
        timestamp = int(self.clock())
        return self.writer.save([Price(ticker, prices[ticker], timestamp) for ticker in Ticker])


class ReadPrices:
    # Keep query logic independent of the database driver.
    def __init__(self, reader: PriceReader) -> None:
        self.reader = reader

    # Return the newest saved observation when one exists.
    def latest(self, ticker: Ticker) -> Price | None:
        prices = self.reader.list_prices(ticker, limit=1)
        return prices[0] if prices else None

    # Read one extra row to determine whether there is another page.
    def history_page(
        self, ticker: Ticker, *, limit: int, before: int | None,
    ) -> tuple[list[Price], int | None]:
        rows = self.reader.list_prices(ticker, end=before, limit=limit + 1)
        items = rows[:limit]
        next_cursor = items[-1].timestamp if len(rows) > limit else None
        return items, next_cursor

    # Return observations from a half-open UTC calendar day.
    def by_date(self, ticker: Ticker, day: date) -> list[Price]:
        start = (day - date(1970, 1, 1)).days * 86400
        return self.reader.list_prices(ticker, start=start, end=start + 86400)
