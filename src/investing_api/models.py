"""Models used by the Investing.com client."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class InvestingSession:
    """HTTP session state required to reuse an authenticated session.

    Cookies and the sign-in response can contain authentication credentials.
    Treat both fields as secrets and do not log or publish them.
    """

    cookies_json: str = field(repr=False)
    auth_response_json: str = field(repr=False)


@dataclass(frozen=True)
class InstrumentPrice:
    """Quote snapshot attached to a search result."""

    last: float | None = None
    change: float | None = None
    change_percent: float | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    bid: float | None = None
    ask: float | None = None
    volume: int | None = None
    fifty_two_week_high: float | None = None
    fifty_two_week_low: float | None = None
    last_price_timestamp: str | None = None


@dataclass(frozen=True)
class Exchange:
    """An investing.com exchange, resolved from its exchange id."""

    id: int
    name: str
    short_name: str
    country: str
    time_zone: str | None = None
    market_link: str | None = None


@dataclass(frozen=True)
class Instrument:
    """One instrument returned by the Investing.com search endpoint.

    The same company appears once per listing (exchange/currency); ``id`` is
    the instrument id used as ``cid`` in Investing.com URLs.
    """

    id: int
    symbol: str
    display_symbol: str
    name: str
    short_name: str
    type: str
    isin: str | None
    exchange: str
    exchange_id: int | None
    country: str
    currency: str
    link: str
    price: InstrumentPrice
    active: bool = True
    parent_id: int | None = None
    ticker: str | None = None
