import json
from decimal import Decimal

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from app.deribit import DeribitClient, DeribitError
from app.domain import Price, Ticker
from app.service import CollectPrices


class MemoryWriter:
    # Capture what the collection service passes to persistence.
    def save(self, prices):
        self.prices = prices
        return len(prices)


# Keep the real HTTP client and control the upstream response locally.
def source_for(response):
    # Return the configured ETH response and a valid BTC response.
    async def index_price(request):
        if request.query["index_name"] == "btc_usd":
            return web.Response(
                text='{"jsonrpc":"2.0","result":{"index_price":123.4567890123456789}}',
                content_type="application/json",
            )
        return response

    app = web.Application()
    app.router.add_get("/public/get_index_price", index_price)

    class LocalSource:
        # Start a loopback server and exercise the real Deribit adapter.
        async def fetch(self):
            async with TestServer(app) as server:
                return await DeribitClient(str(server.make_url("/")), timeout=2).fetch()

    return LocalSource()


# Store a complete snapshot once with the same UNIX timestamp on both rows.
def test_collect_prices():
    source = source_for(web.json_response({"jsonrpc": "2.0", "result": {"index_price": 1234}}))
    writer = MemoryWriter()
    assert CollectPrices(source, writer, clock=lambda: 1700000012.9).run() == 2
    assert writer.prices == [
        Price(Ticker.BTC_USD, Decimal("123.4567890123456789"), 1700000012),
        Price(Ticker.ETH_USD, Decimal("1234"), 1700000012),
    ]


# Leave storage untouched when one index is unavailable or malformed.
@pytest.mark.parametrize(("status", "body"), [
    (429, "{}"),
    (503, "{}"),
    (200, '{"jsonrpc":"2.0","error":{"code":-1}}'),
    (200, '{"jsonrpc":"2.0","result":{}}'),
    (200, '{"jsonrpc":"2.0","result":{"index_price":-1}}'),
    (200, '{"jsonrpc":"2.0","result":{"index_price":NaN}}'),
    (200, json.dumps({"jsonrpc": "2.0", "result": {"index_price": True}})),
    (200, "invalid json"),
])
def test_failed_snapshot(status, body):
    source = source_for(web.Response(status=status, text=body, content_type="application/json"))
    writer = MemoryWriter()
    with pytest.raises(DeribitError, match="eth_usd"):
        CollectPrices(source, writer).run()
    assert not hasattr(writer, "prices")
