from sqlalchemy import (
    BigInteger, CheckConstraint, Column, Index, MetaData, Numeric, String, Table,
    create_engine, select,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from app.config import Settings
from app.domain import Price, Ticker


# Create a process-local repository with a pool that checks stale connections.
def create_repository(settings: Settings) -> "PostgresPrices":
    return PostgresPrices(create_engine(settings.database_url(), pool_pre_ping=True))


class PostgresPrices:
    # Define a schema shared by the read API and worker.
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.metadata = MetaData()
        self.table = Table(
            "index_prices",
            self.metadata,
            Column("ticker", String(7), primary_key=True),
            Column("minute", BigInteger, primary_key=True),
            Column("price", Numeric(), nullable=False),
            Column("timestamp", BigInteger, nullable=False),
            CheckConstraint("ticker IN ('btc_usd', 'eth_usd')"),
            CheckConstraint("price > 0"),
            CheckConstraint("timestamp >= 0 AND minute = timestamp / 60"),
        )
        Index("ix_index_prices_ticker_timestamp", self.table.c.ticker, self.table.c.timestamp)

    # Initialize the price table on a fresh PostgreSQL volume.
    def initialize(self) -> None:
        self.metadata.create_all(self.engine)

    # Write both prices atomically and ignore samples already saved for that minute.
    def save(self, prices: list[Price]) -> int:
        statement = insert(self.table).values([
            {"ticker": item.ticker.value, "minute": item.timestamp // 60,
             "price": item.price, "timestamp": item.timestamp}
            for item in prices
        ]).on_conflict_do_nothing(index_elements=["ticker", "minute"]).returning(
            self.table.c.ticker,
        )
        with self.engine.begin() as connection:
            return len(connection.execute(statement).all())

    # Query the indexed ticker and timestamp columns.
    def list_prices(
        self, ticker: Ticker, *, start: int | None = None,
        end: int | None = None, limit: int | None = None,
    ) -> list[Price]:
        table = self.table
        query = select(table.c.ticker, table.c.price, table.c.timestamp).where(
            table.c.ticker == ticker.value,
        ).order_by(table.c.timestamp.desc())
        if start is not None:
            query = query.where(table.c.timestamp >= start)
        if end is not None:
            query = query.where(table.c.timestamp < end)
        if limit is not None:
            query = query.limit(limit)
        with self.engine.connect() as connection:
            return [Price(Ticker(row.ticker), row.price, row.timestamp)
                    for row in connection.execute(query)]
