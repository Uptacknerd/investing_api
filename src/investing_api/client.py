"""Async HTTP client for Investing.com authentication and instrument search."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from typing_extensions import Self

import httpx
from connectors_contract import (
    Account,
    Capabilities,
    CashBalance,
    ConnectorDataError,
    ConnectorHTTPError,
    ConnectorNotSupportedError,
    LoginOutcome,
    LoginStatus,
    PortfolioValuePoint,
    Position,
    Transaction,
    TransactionKind,
    TwoFactorMethod,
)

from investing_api.exceptions import (
    AuthenticationChallengeError,
    AuthenticationError,
    LogoutError,
)
from investing_api.models import Exchange, Instrument, InstrumentPrice, InvestingSession

_HOME_URL = "https://www.investing.com/"
_POPUP_URL = "https://www.investing.com/members-admin/auth/getSignInPopUp"
_LOGIN_URL = "https://www.investing.com/members-admin/auth/signInByEmail"
_LOGOUT_URL = "https://www.investing.com/next/user/sign-out"
_SEARCH_URL = "https://endpoints.investing.com/pd-instruments/v1/instruments/search"
_EXCHANGES_URL = "https://endpoints.investing.com/pd-instruments/v1/exchanges"
_LOGIN_TOKEN = "12345"
_AUTH_COMPLETE_ACTION = json.dumps(
    {"type": "topBar", "location": {"path": "/", "search": "", "hash": ""}, "mmID": 1},
    separators=(",", ":"),
)
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
}
_CHALLENGE_MARKERS = ("captcha", "verify you are human", "enable javascript and cookies")
_FAILURE_MARKERS = (
    "invalid_email_pwd",
    "invalid_email",
    "invalid_password",
    "wrong email",
    "wrong password",
    "error",
    "failed",
)


class InvestingClient:
    """Contract-compatible Investing.com HTTP connector.

    Authentication is supported; account and portfolio data operations are
    explicitly unsupported because no stable data endpoints are implemented.
    """

    broker = "investing.com"

    def __init__(self, *, timeout_seconds: float = 20.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        self.timeout_seconds = timeout_seconds
        self.session: InvestingSession | None = None

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities()

    @property
    def authenticated(self) -> bool:
        return self.session is not None

    def set_session(self, session: InvestingSession) -> None:
        """Activate a session loaded by an application-level secure store."""
        self.session = session

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Release client resources (requests use short-lived HTTP clients)."""

    async def login(self, username: str, password: str) -> LoginOutcome:
        """Authenticate and keep the returned cookie session on this client.

        The home page and sign-in popup are fetched first to establish the
        server-side cookies expected by the sign-in endpoint. The endpoint is
        undocumented and may reject non-browser HTTP clients or require a
        human verification challenge.
        """
        self.session = None
        async with httpx.AsyncClient(
            headers={**_HEADERS, "Origin": "https://www.investing.com", "Referer": _HOME_URL},
            timeout=self.timeout_seconds,
            follow_redirects=True,
        ) as client:
            try:
                home = await client.get(_HOME_URL)
                home.raise_for_status()
                popup = await client.get(_POPUP_URL)
                popup.raise_for_status()
                response = await client.post(
                    _LOGIN_URL,
                    files={
                        "email": (None, username),
                        "password": (None, password),
                        "logintoken": (None, _LOGIN_TOKEN),
                        "includeTranslations": (None, "true"),
                        "onAuthCompleteAction": (None, _AUTH_COMPLETE_ACTION),
                    },
                )
            except httpx.HTTPError as exc:
                if getattr(exc, "response", None) is not None and exc.response.status_code in (
                    403,
                    429,
                ):
                    raise AuthenticationChallengeError(
                        "Investing.com requires human verification for HTTP sign-in"
                    ) from exc
                raise ConnectorHTTPError(
                    "Investing.com HTTP sign-in request failed"
                ) from exc

            body = response.text
            lowered = body.casefold()
            if response.status_code in (403, 429) or any(
                marker in lowered for marker in _CHALLENGE_MARKERS
            ):
                raise AuthenticationChallengeError(
                    "Investing.com blocked HTTP sign-in or requires human verification"
                )
            if response.is_error:
                raise ConnectorHTTPError(
                    f"Investing.com sign-in returned HTTP {response.status_code}",
                    status_code=response.status_code,
                )

            try:
                result = response.json()
            except ValueError as exc:
                raise ConnectorDataError(
                    "Investing.com sign-in returned an unexpected non-JSON response"
                ) from exc
            if not isinstance(result, dict):
                raise ConnectorDataError(
                    "Investing.com returned an unexpected sign-in response"
                )

            outcome = str(result.get("response", "")).casefold()
            message = str(result.get("msg", result.get("message", ""))).casefold()
            if outcome != "ok" or any(
                marker in outcome or marker in message for marker in _FAILURE_MARKERS
            ):
                raise AuthenticationError("Investing.com rejected the supplied credentials")

            cookies = _serialize_cookies(client.cookies.jar)
            if not any(cookie["name"] == "ses_id" and cookie["value"] for cookie in cookies):
                raise AuthenticationError(
                    'Investing.com reported success but did not set the "ses_id" session cookie'
                )
            self.session = InvestingSession(
                cookies_json=json.dumps(cookies),
                auth_response_json=json.dumps(result),
            )
            return LoginOutcome(status=LoginStatus.SUCCESS)

    async def search(self, query: str, *, domain_id: int = 1) -> list[Instrument]:
        """Search instruments by name, symbol, or ISIN.

        Calls the same public endpoint the investing.com search box uses.
        The endpoint requires no authentication. Returns one entry per
        listing (exchange/currency) matching *query*, ordered by the site's
        relevance ranking. Each result carries ``exchange`` (the short name
        from the search payload) and ``exchange_id``; use :meth:`get_exchanges`
        to resolve the full exchange name.

        Raises:
            ConnectorHTTPError: the request failed at the HTTP level.
            ConnectorDataError: the response was not in the expected format.
        """
        if not query or not query.strip():
            raise ValueError("query must be a non-empty string")
        headers = {**_HEADERS, "Referer": _HOME_URL}
        try:
            async with httpx.AsyncClient(
                headers=headers, timeout=self.timeout_seconds
            ) as client:
                response = await client.get(
                    _SEARCH_URL, params={"query": query.strip(), "domain_id": domain_id}
                )
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ConnectorHTTPError(
                "Investing.com instrument search request failed"
            ) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise ConnectorDataError(
                "Investing.com search returned an unexpected non-JSON response"
            ) from exc
        if not isinstance(payload, dict) or not isinstance(
            payload.get("instruments"), list
        ):
            raise ConnectorDataError(
                "Investing.com search returned an unexpected response shape"
            )
        return [
            instrument
            for item in payload["instruments"]
            if (instrument := _parse_instrument(item)) is not None
        ]

    async def get_exchanges(self, exchange_ids: list[int]) -> list[Exchange]:
        """Resolve exchange ids to exchange details (full name, country, ...).

        Calls the public endpoint the site uses to describe exchanges. The
        search payload only contains ``exchange_id`` and the short name; this
        endpoint adds ``long_name`` (e.g. ``"Paris Stock Exchange"``) and the
        time zone.

        Raises:
            ConnectorHTTPError: the request failed at the HTTP level.
            ConnectorDataError: the response was not in the expected format.
        """
        if not exchange_ids:
            raise ValueError("exchange_ids must not be empty")
        headers = {**_HEADERS, "Referer": _HOME_URL}
        params = [("exchange_ids", str(exchange_id)) for exchange_id in exchange_ids]
        params.append(("domain_id", "1"))
        try:
            async with httpx.AsyncClient(
                headers=headers, timeout=self.timeout_seconds
            ) as client:
                response = await client.get(_EXCHANGES_URL, params=params)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ConnectorHTTPError(
                "Investing.com exchange lookup request failed"
            ) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise ConnectorDataError(
                "Investing.com exchange lookup returned an unexpected non-JSON response"
            ) from exc
        if not isinstance(payload, list):
            raise ConnectorDataError(
                "Investing.com exchange lookup returned an unexpected response shape"
            )
        return [
            exchange
            for item in payload
            if (exchange := _parse_exchange(item)) is not None
        ]

    async def login_with_2fa(
        self,
        username: str,
        password: str,
        code: str,
        method: TwoFactorMethod,
        *,
        trusted_device: bool = False,
    ) -> LoginOutcome:
        raise ConnectorNotSupportedError(
            "Investing.com email login does not expose a supported 2FA flow"
        )

    async def logout(self, session: InvestingSession | None = None) -> None:
        """Revoke the session through the site's sign-out endpoint."""
        session = session or self.session
        if session is None:
            return
        cookies = json.loads(session.cookies_json)
        headers = {
            **_HEADERS,
            "Origin": "https://www.investing.com",
            "Referer": _HOME_URL,
        }
        try:
            async with httpx.AsyncClient(
                headers=headers,
                cookies={cookie["name"]: cookie["value"] for cookie in cookies},
                timeout=self.timeout_seconds,
                follow_redirects=True,
            ) as client:
                response = await client.get(_LOGOUT_URL)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LogoutError("Investing.com HTTP sign-out request failed") from exc
        self.session = None

    async def restore_session(self, username: str) -> bool:
        raise ConnectorNotSupportedError("Investing.com session persistence is not supported")

    async def verify_session(self) -> bool:
        raise ConnectorNotSupportedError("Investing.com has no implemented session verification")

    async def list_accounts(self) -> list[Account]:
        raise ConnectorNotSupportedError("Investing.com account listing is not supported")

    async def list_positions(self, account_id: str) -> list[Position]:
        raise ConnectorNotSupportedError("Investing.com positions are not supported")

    async def get_portfolio_value(
        self, account_id: str, period: str = "ONE_YEAR"
    ) -> list[PortfolioValuePoint]:
        raise ConnectorNotSupportedError("Investing.com portfolio history is not supported")

    async def list_transactions(
        self,
        account_id: str,
        *,
        from_date: date | None = None,
        to_date: date | None = None,
        kinds: list[TransactionKind] | None = None,
    ) -> list[Transaction]:
        raise ConnectorNotSupportedError("Investing.com transactions are not supported")

    async def get_cash(self, account_id: str) -> list[CashBalance]:
        raise ConnectorNotSupportedError("Investing.com cash balances are not supported")


def _serialize_cookies(cookie_jar) -> list[dict[str, object]]:
    return [
        {
            "name": cookie.name,
            "value": cookie.value,
            "domain": cookie.domain,
            "path": cookie.path,
            "secure": cookie.secure,
            "expires": cookie.expires,
        }
        for cookie in cookie_jar
    ]


def _parse_instrument(item: Any) -> Instrument | None:
    """Convert one raw search result to an :class:`Instrument`.

    Returns ``None`` when the item lacks the fields required to identify it.
    """
    if not isinstance(item, dict):
        return None
    try:
        instrument_id = int(item["id"])
        symbol = str(item["symbol"])
    except (KeyError, TypeError, ValueError):
        return None
    price_raw = item.get("price") if isinstance(item.get("price"), dict) else {}
    price = InstrumentPrice(
        last=_as_float(price_raw.get("last")),
        change=_as_float(price_raw.get("change")),
        change_percent=_as_float(price_raw.get("change_percent")),
        open=_as_float(price_raw.get("open")),
        high=_as_float(price_raw.get("high")),
        low=_as_float(price_raw.get("low")),
        bid=_as_float(price_raw.get("bid")),
        ask=_as_float(price_raw.get("ask")),
        volume=_as_int(price_raw.get("volume")),
        fifty_two_week_high=_as_float(price_raw.get("fifty_two_week_high")),
        fifty_two_week_low=_as_float(price_raw.get("fifty_two_week_low")),
        last_price_timestamp=_as_str(price_raw.get("last_price_timestamp")),
    )
    parent_id = item.get("parent_id")
    exchange_id = item.get("exchange_id")
    return Instrument(
        id=instrument_id,
        symbol=symbol,
        display_symbol=_as_str(item.get("display_symbol")) or symbol,
        name=_as_str(item.get("long_name")) or _as_str(item.get("short_name")) or symbol,
        short_name=_as_str(item.get("short_name")) or symbol,
        type=_as_str(item.get("type")) or "",
        isin=_as_str(item.get("ISIN")),
        exchange=_as_str(item.get("exchange_short_name")) or "",
        exchange_id=int(exchange_id) if isinstance(exchange_id, (int, float)) else None,
        country=_as_str(item.get("country")) or "",
        currency=_as_str(item.get("currency_code")) or "",
        link=_as_str(item.get("link")) or "",
        price=price,
        active=bool(item.get("active", True)),
        parent_id=int(parent_id) if isinstance(parent_id, (int, float)) else None,
        ticker=_as_str(item.get("ticker")),
    )


def _parse_exchange(item: Any) -> Exchange | None:
    """Convert one raw exchange entry to an :class:`Exchange`."""
    if not isinstance(item, dict):
        return None
    try:
        exchange_id = int(item["id"])
    except (KeyError, TypeError, ValueError):
        return None
    return Exchange(
        id=exchange_id,
        name=_as_str(item.get("long_name")) or _as_str(item.get("short_name")) or "",
        short_name=_as_str(item.get("short_name")) or "",
        country=_as_str(item.get("country")) or "",
        time_zone=_as_str(item.get("time_zone")),
        market_link=_as_str(item.get("market_link")),
    )


def _as_float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _as_int(value: Any) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


def _as_str(value: Any) -> str | None:
    return str(value) if isinstance(value, str) and value else None


