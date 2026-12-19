"""Tests for Investing.com instrument search."""

from typing import ClassVar

import httpx
import pytest
from connectors_contract import ConnectorDataError, ConnectorHTTPError
from investing_api import Exchange, Instrument, InvestingClient


class FakeResponse:
    def __init__(self, *, json_data=None, text="", status_code=200):
        self._json_data = json_data
        self.text = text
        self.status_code = status_code

    def json(self):
        if self._json_data is None:
            raise ValueError("no JSON")
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://endpoints.investing.com/test")
            raise httpx.HTTPStatusError(
                "error", request=request, response=httpx.Response(self.status_code)
            )


class FakeAsyncClient:
    """Records requests and returns queued responses or raises queued errors."""

    instances: ClassVar[list["FakeAsyncClient"]] = []

    def __init__(self, *, responses=None, errors=None, **kwargs):
        self.init_kwargs = kwargs
        self.responses = list(responses or [])
        self.errors = list(errors or [])
        self.requests: list[httpx.Request] = []
        FakeAsyncClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def get(self, url, *, params=None):
        self.requests.append(httpx.Request("GET", url, params=params))
        if self.errors:
            raise self.errors.pop(0)
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def _reset_instances():
    FakeAsyncClient.instances = []
    yield
    FakeAsyncClient.instances = []


def install_fake_http(monkeypatch, *, responses=None, errors=None):
    monkeypatch.setattr(
        "investing_api.client.httpx.AsyncClient",
        lambda **kwargs: FakeAsyncClient(responses=responses, errors=errors, **kwargs),
    )


SAMPLE_INSTRUMENT = {
    "ISIN": "FR0000120073",
    "active": True,
    "client_type": "Stock",
    "country": "France",
    "currency_code": "EUR",
    "display_symbol": "AIRP",
    "exchange_id": 9,
    "exchange_short_name": "Paris",
    "id": 389,
    "link": "/equities/air-liquide",
    "long_name": "Air Liquide SA",
    "parent_id": 0,
    "price": {
        "change": -1.78,
        "change_percent": -0.95,
        "fifty_two_week_high": 196.2,
        "fifty_two_week_low": 140.78,
        "high": 185.76,
        "last": 184.84,
        "low": 181.82,
        "open": 185.5,
        "volume": 1350894,
    },
    "short_name": "Air Liquide",
    "symbol": "AIRP",
    "type": "Equities",
}


async def test_search_returns_parsed_instruments(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[FakeResponse(json_data={"instruments": [SAMPLE_INSTRUMENT]})],
    )

    results = await InvestingClient().search("FR0000120073")

    assert len(results) == 1
    instrument = results[0]
    assert isinstance(instrument, Instrument)
    assert instrument.id == 389
    assert instrument.symbol == "AIRP"
    assert instrument.isin == "FR0000120073"
    assert instrument.name == "Air Liquide SA"
    assert instrument.exchange == "Paris"
    assert instrument.exchange_id == 9
    assert instrument.currency == "EUR"
    assert instrument.price.last == 184.84
    assert instrument.price.change_percent == -0.95
    assert instrument.price.volume == 1350894


async def test_search_sends_expected_request(monkeypatch):
    install_fake_http(monkeypatch, responses=[FakeResponse(json_data={"instruments": []})])

    await InvestingClient().search(" air liquide ")

    request = FakeAsyncClient.instances[0].requests[0]
    assert str(request.url).startswith(
        "https://endpoints.investing.com/pd-instruments/v1/instruments/search"
    )
    assert request.url.params["query"] == "air liquide"
    assert request.url.params["domain_id"] == "1"
    assert "Referer" in FakeAsyncClient.instances[0].init_kwargs["headers"]


async def test_search_rejects_empty_query(monkeypatch):
    install_fake_http(monkeypatch, responses=[])

    with pytest.raises(ValueError, match="non-empty"):
        await InvestingClient().search("   ")

    assert FakeAsyncClient.instances == []


async def test_search_skips_items_without_id_or_symbol(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[
            FakeResponse(
                json_data={"instruments": [{"symbol": "X"}, SAMPLE_INSTRUMENT]}
            )
        ],
    )

    results = await InvestingClient().search("FR0000120073")

    assert [item.id for item in results] == [389]


async def test_search_handles_missing_optional_fields(monkeypatch):
    minimal = {"id": 1, "symbol": "BTC"}
    install_fake_http(monkeypatch, responses=[FakeResponse(json_data={"instruments": [minimal]})])

    results = await InvestingClient().search("BTC")

    assert results[0].display_symbol == "BTC"
    assert results[0].name == "BTC"
    assert results[0].isin is None
    assert results[0].price.last is None


async def test_search_raises_http_error_on_transport_failure(monkeypatch):
    request = httpx.Request("GET", "https://endpoints.investing.com/test")
    install_fake_http(monkeypatch, errors=[httpx.ConnectError("boom", request=request)])

    with pytest.raises(ConnectorHTTPError, match="search request failed"):
        await InvestingClient().search("FR0000120073")


async def test_search_raises_data_error_on_non_json(monkeypatch):
    install_fake_http(monkeypatch, responses=[FakeResponse(text="<html>")])

    with pytest.raises(ConnectorDataError, match="non-JSON"):
        await InvestingClient().search("FR0000120073")


async def test_search_raises_data_error_on_unexpected_shape(monkeypatch):
    install_fake_http(monkeypatch, responses=[FakeResponse(json_data={"results": []})])

    with pytest.raises(ConnectorDataError, match="unexpected response shape"):
        await InvestingClient().search("FR0000120073")


SAMPLE_EXCHANGE = {
    "country": "France",
    "country_id": 22,
    "crypto": False,
    "id": 9,
    "long_name": "Paris Stock Exchange",
    "market_link": "/markets/france",
    "short_name": "Paris",
    "time_zone": "Europe/Berlin",
}


async def test_get_exchanges_returns_parsed_exchanges(monkeypatch):
    install_fake_http(
        monkeypatch, responses=[FakeResponse(json_data=[SAMPLE_EXCHANGE])]
    )

    results = await InvestingClient().get_exchanges([9])

    assert len(results) == 1
    exchange = results[0]
    assert isinstance(exchange, Exchange)
    assert exchange.id == 9
    assert exchange.name == "Paris Stock Exchange"
    assert exchange.short_name == "Paris"
    assert exchange.country == "France"
    assert exchange.time_zone == "Europe/Berlin"
    assert exchange.market_link == "/markets/france"


async def test_get_exchanges_sends_expected_request(monkeypatch):
    install_fake_http(monkeypatch, responses=[FakeResponse(json_data=[])])

    await InvestingClient().get_exchanges([9, 4])

    request = FakeAsyncClient.instances[0].requests[0]
    assert str(request.url).startswith(
        "https://endpoints.investing.com/pd-instruments/v1/exchanges"
    )
    assert request.url.params.get_list("exchange_ids") == ["9", "4"]
    assert request.url.params["domain_id"] == "1"


async def test_get_exchanges_rejects_empty_ids(monkeypatch):
    install_fake_http(monkeypatch, responses=[])

    with pytest.raises(ValueError, match="empty"):
        await InvestingClient().get_exchanges([])

    assert FakeAsyncClient.instances == []


async def test_get_exchanges_skips_items_without_id(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[FakeResponse(json_data=[{"short_name": "X"}, SAMPLE_EXCHANGE])],
    )

    results = await InvestingClient().get_exchanges([9])

    assert [item.id for item in results] == [9]


async def test_get_exchanges_raises_http_error_on_transport_failure(monkeypatch):
    request = httpx.Request("GET", "https://endpoints.investing.com/test")
    install_fake_http(monkeypatch, errors=[httpx.ConnectError("boom", request=request)])

    with pytest.raises(ConnectorHTTPError, match="exchange lookup request failed"):
        await InvestingClient().get_exchanges([9])


async def test_get_exchanges_raises_data_error_on_unexpected_shape(monkeypatch):
    install_fake_http(monkeypatch, responses=[FakeResponse(json_data={"exchanges": []})])

    with pytest.raises(ConnectorDataError, match="unexpected response shape"):
        await InvestingClient().get_exchanges([9])