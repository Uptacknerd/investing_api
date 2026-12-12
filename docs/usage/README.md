# Using investing-api

The public entry point is `InvestingClient`. Its supported operations are
authentication, managing the resulting session, and sign-out. The package does
not implement account or investment data access.

## Create and close a client

Use the client as an async context manager. The current HTTP requests use
short-lived `httpx` clients, and exiting the context calls `close()`.

```python
import asyncio

from investing_api import InvestingClient


async def main() -> None:
    async with InvestingClient(timeout_seconds=20) as client:
        print(client.authenticated)  # False until login succeeds


asyncio.run(main())
```

`timeout_seconds` must be greater than zero.

## Log in

Call `login(username, password)`. On success it returns a `LoginOutcome` with
`LoginStatus.SUCCESS` and stores the reusable session on `client.session`.

```python
import asyncio

from investing_api import InvestingClient
from connectors_contract import LoginStatus


async def main() -> None:
    async with InvestingClient() as client:
        outcome = await client.login("you@example.com", "your-password")
        if outcome.status is LoginStatus.SUCCESS:
            print(client.authenticated)  # True
            session = client.session
            # Pass `session` to your own secure persistence layer if needed.


asyncio.run(main())
```

Do not print, log, or commit the session. `InvestingSession` contains serialized
cookies and the sign-in response. Use an OS keyring or another secure store if
you need persistence; this library does not persist sessions itself.

Sign-in can raise:

- `AuthenticationError` when credentials are rejected or the expected session
  cookie is missing.
- `AuthenticationChallengeError` when the site blocks the request or requires
  human verification. The library does not bypass challenges.
- `ConnectorHTTPError` for other HTTP failures.
- `ConnectorDataError` if the response is not in the expected format.

The endpoint is undocumented and the current request format may need updating
if Investing.com changes its browser sign-in flow. See
[the endpoint notes](../endpoints/README.md).

## Attach a previously loaded session

If your application securely loaded an `InvestingSession`, activate it on a
client with `set_session(session)`. This marks the client as having a session;
it does not contact Investing.com or verify that the session is still valid.

```python
async with InvestingClient() as client:
    client.set_session(session)
    assert client.authenticated
    await client.logout()
```

## Log out

Call `logout()` to sign out using `client.session`. You can also pass an
explicit `InvestingSession`, for example one loaded from secure storage.

```python
async with InvestingClient() as client:
    client.set_session(session)
    await client.logout()
    assert not client.authenticated
```

`logout()` is a no-op when no session is available. It raises `LogoutError` if
the sign-out request fails. Applications that persist sessions should delete
their stored copy after successful sign-out.

## Unsupported contract actions

The following methods are part of the connector interface but currently raise
`ConnectorNotSupportedError`:

- `login_with_2fa()`
- `restore_session()` and `verify_session()`
- `list_accounts()`, `list_positions()`, `get_portfolio_value()`,
  `list_transactions()`, and `get_cash()`

The client advertises no portfolio capabilities. No market data or portfolio
operations are provided.
