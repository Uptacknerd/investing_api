"""Async HTTP authentication for Investing.com."""

from __future__ import annotations

import json
from datetime import date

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
from investing_api.models import InvestingSession

_HOME_URL = "https://www.investing.com/"
_POPUP_URL = "https://www.investing.com/members-admin/auth/getSignInPopUp"
_LOGIN_URL = "https://www.investing.com/members-admin/auth/signInByEmail"
_LOGOUT_URL = "https://www.investing.com/next/user/sign-out"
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

    async def __aenter__(self) -> "InvestingClient":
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


