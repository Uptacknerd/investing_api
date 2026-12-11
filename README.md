# investing-api

Async Investing.com connector implementing `connectors_contract.BrokerConnector`.
The client makes HTTP requests with `httpx`; it does not launch a browser.

## Install

```bash
pip install -e .
```

## Usage

```python
from investing_api import InvestingClient

async with InvestingClient() as client:
    outcome = await client.login("email@example.com", "your-password")
    # The authenticated cookies are available as client.session.
    if outcome.status.value == "success":
        await client.logout()
```

`login()` first fetches the Investing.com home page and sign-in popup, then
posts the email and password to
`/members-admin/auth/signInByEmail`. The returned `InvestingSession` keeps the
HTTP cookies, including the `ses_id` session cookie, and the endpoint response.
Treat the session as a secret; do not log it or commit it.

`login()` returns the contract's `LoginOutcome`; the reusable HTTP session is
kept in `client.session`. `logout()` sends those cookies to
`/next/user/sign-out` with an HTTP GET request. The client advertises no
portfolio capabilities because account, positions, history, transactions,
and cash operations are not implemented. Unsupported contract methods raise
`ConnectorNotSupportedError`. The login is considered successful only when
the endpoint returns `{"response":"OK"}` and sets a non-empty `ses_id` cookie.

Investing.com does not document this endpoint as a public API, and it may
change or reject standalone HTTP clients. If it returns an anti-bot or human
verification challenge, the client raises `AuthenticationChallengeError` and
does not try to bypass it.

This package only handles authentication. It does not collect, store, or
redistribute market data.
