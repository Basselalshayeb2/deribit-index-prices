import logging
import re
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.domain import Price, PriceReader, Ticker
from app.repository import create_repository
from app.service import ReadPrices


# Accept calendar dates in the documented format only.
def parse_day(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use YYYY-MM-DD")
    return date.fromisoformat(value)


TickerQuery = Annotated[Ticker, Query(description="Deribit USD index ticker")]
DateQuery = Annotated[
    date,
    BeforeValidator(parse_day),
    Query(alias="date", description="UTC calendar day in YYYY-MM-DD", examples=["2026-12-01"]),
]


class PriceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: Ticker
    price: Decimal = Field(description="Exact USD index price encoded as a decimal string")
    timestamp: int = Field(ge=0, description="Snapshot receipt time in UNIX seconds")


class ErrorResponse(BaseModel):
    detail: str


class HistoryPage(BaseModel):
    items: list[PriceResponse]
    next_cursor: int | None = Field(
        description="Pass this timestamp as before on the next request. Null ends the history.",
    )


# Assemble the API and allow tests to supply a fake reader.
def create_app(reader: PriceReader | None = None) -> FastAPI:
    repository = create_repository(Settings()) if reader is None else None
    service = ReadPrices(repository if repository is not None else reader)

    # Close the API process's connection pool on shutdown.
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            if repository is not None:
                repository.engine.dispose()

    app = FastAPI(title="Deribit Index Prices", version="2.0.0", lifespan=lifespan)
    unavailable = {503: {"model": ErrorResponse, "description": "Database unavailable"}}

    # Report database connection failures without exposing connection details.
    @app.exception_handler(OperationalError)
    async def database_unavailable(_: Request, exc: OperationalError) -> JSONResponse:
        logging.getLogger(__name__).warning("Price database unavailable: %s", type(exc.orig).__name__)
        return JSONResponse(status_code=503, content={"detail": "Price database unavailable"})

    # Return one history page with an exclusive cursor for older observations.
    @app.get("/prices", response_model=HistoryPage, responses=unavailable)
    def history(
        ticker: TickerQuery,
        limit: Annotated[int, Query(ge=1, le=500, description="Maximum rows per page")] = 100,
        before: Annotated[int | None, Query(
            ge=0, le=2**63 - 1, description="Return rows older than this UNIX timestamp",
        )] = None,
    ) -> HistoryPage:
        """Return observations newest first. Follow next_cursor with the same ticker."""
        items, cursor = service.history_page(ticker, limit=limit, before=before)
        return HistoryPage(
            items=[PriceResponse.model_validate(item) for item in items], next_cursor=cursor,
        )

    # Return a 404 until the ticker has a saved observation.
    @app.get(
        "/prices/latest",
        response_model=PriceResponse,
        responses={**unavailable, 404: {"model": ErrorResponse, "description": "No saved price"}},
    )
    def latest(ticker: TickerQuery) -> Price:
        """Return the most recent saved observation."""
        price = service.latest(ticker)
        if price is None:
            raise HTTPException(status_code=404, detail="No price found for ticker")
        return price

    # Apply the UTC date boundaries to the saved observations.
    @app.get("/prices/by-date", response_model=list[PriceResponse], responses=unavailable)
    def by_date(ticker: TickerQuery, day: DateQuery) -> list[Price]:
        """Return observations from the requested UTC day, newest first."""
        return service.by_date(ticker, day)

    return app
