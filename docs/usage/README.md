# Using investing-api

The public entry point is `InvestingClient`. Its supported operations are
authentication, managing the resulting session, sign-out, and instrument
search. The package does not implement account or investment data access.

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

## Search instruments

Call `search(query)` to look up instruments by name, symbol, or ISIN. The
search endpoint is public: no login is required.

```python
import asyncio

from investing_api import InvestingClient


async def main() -> None:
    async with InvestingClient() as client:
        results = await client.search("FR0000120073")  # Air Liquide ISIN
        for instrument in results:
            print(
                instrument.id,          # cid used in investing.com URLs
                instrument.symbol,
                instrument.exchange,
                instrument.price.last,
            )


asyncio.run(main())
```

Each result is an `Instrument` with `id`, `symbol`, `display_symbol`, `name`,
`short_name`, `type`, `isin`, `exchange` (short name, e.g. `"Paris"`),
`exchange_id`, `country`, `currency`, `link`, `parent_id`, `ticker`,
`active`, and a `price` (`InstrumentPrice`) with `last`, `change`,
`change_percent`, `open`, `high`, `low`, `bid`, `ask`, `volume`, 52-week
range, and `last_price_timestamp`. The same company can appear once per
listing (exchange/currency).

An empty or whitespace-only query raises `ValueError`. HTTP failures raise
`ConnectorHTTPError`; unexpected response data raises `ConnectorDataError`.
See [the endpoint notes](../endpoints/README.md).

### Resolve full exchange names

The search payload only carries the exchange short name and id. Use
`get_exchanges(exchange_ids)` to get the full name (`"Paris Stock Exchange"`),
country, and time zone:

```python
async with InvestingClient() as client:
    results = await client.search("FR0000120073")
    exchange_ids = sorted({i.exchange_id for i in results if i.exchange_id})
    exchanges = {e.id: e for e in await client.get_exchanges(exchange_ids)}
    for instrument in results:
        exchange = exchanges[instrument.exchange_id]
        print(instrument.symbol, exchange.name, exchange.time_zone)
```

Each `Exchange` has `id`, `name` (long name), `short_name`, `country`,
`time_zone`, and `market_link`. An empty `exchange_ids` list raises
`ValueError`.

## Unsupported contract actions

The following methods are part of the connector interface but currently raise
`ConnectorNotSupportedError`:

- `login_with_2fa()`
- `restore_session()` and `verify_session()`
- `list_accounts()`, `list_positions()`, `get_portfolio_value()`,
  `list_transactions()`, and `get_cash()`

The client advertises no portfolio capabilities. No market data or portfolio
operations are provided.
