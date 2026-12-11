"""Models used by the Investing.com authentication client."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class InvestingSession:
    """HTTP session state required to reuse an authenticated session.

    Cookies and the sign-in response can contain authentication credentials.
    Treat both fields as secrets and do not log or publish them.
    """

    cookies_json: str = field(repr=False)
    auth_response_json: str = field(repr=False)
