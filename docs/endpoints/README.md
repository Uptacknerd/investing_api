# Implemented Investing.com endpoints

This page records the Investing.com HTTP endpoints currently called by
`investing_api.client.InvestingClient`. These are undocumented site endpoints,
not a supported public API, and can change without notice.

## Sign-in sequence

The client uses one `httpx.AsyncClient` for the whole flow so cookies set by
each response are carried forward.

| Step | Method and path | Purpose |
| --- | --- | --- |
| 1 | `GET https://www.investing.com/` | Establish initial site cookies. |
| 2 | `GET https://www.investing.com/members-admin/auth/getSignInPopUp` | Fetch the sign-in popup and establish any cookies it sets. |
| 3 | `POST https://www.investing.com/members-admin/auth/signInByEmail` | Submit email sign-in fields. |

The POST currently uses multipart form data with these fields:

| Field | Current value |
| --- | --- |
| `email` | `username` passed to `InvestingClient.login()` |
| `password` | `password` passed to `InvestingClient.login()` |
| `logintoken` | Current `_LOGIN_TOKEN` constant (`12345`) |
| `includeTranslations` | `true` |
| `onAuthCompleteAction` | JSON describing a top bar action at `/` |

The response is expected to be JSON with `response: "OK"`; a non-empty `ses_id`
cookie must also be present before the client considers sign-in successful.
The response body is retained in `InvestingSession.auth_response_json`, and the
cookie jar is serialized to `InvestingSession.cookies_json`. Both may contain
secret or identifying data.

> The sign-in token and request fields are implementation details, not a
> verified or stable Investing.com contract. In particular, the token is
> currently a static constant; a live site flow may require a value supplied by
> the popup or another browser-generated value. Compare with a successful
> browser request when troubleshooting sign-in failures.

## Sign-out

`InvestingClient.logout()` calls:

```text
GET https://www.investing.com/next/user/sign-out
```

It sends the saved cookies and follows redirects. A non-success HTTP response
raises `LogoutError`. On success, the active client session is cleared.

## Instrument search

`InvestingClient.search(query)` calls the same public endpoint the
investing.com search box uses:

```text
GET https://endpoints.investing.com/pd-instruments/v1/instruments/search
    ?query=<query>&domain_id=1
```

The endpoint requires no authentication and no cookies; it accepts names,
symbols, and ISINs (for example `FR0000120073` returns Air Liquide listings
on Paris, Switzerland, Xetra, London, and Vienna). The response is JSON with
an `instruments` array; each entry carries `id` (the `cid` used in
investing.com URLs), `symbol`, `display_symbol`, `long_name`, `short_name`,
`type`, `ISIN`, `exchange_short_name`, `country`, `currency_code`, `link`,
`parent_id`, and a `price` object (`last`, `change`, `change_percent`,
`open`, `high`, `low`, `bid`, `ask`, `volume`, 52-week range, and
`last_price_timestamp`). Entries are parsed into `Instrument` /
`InstrumentPrice` dataclasses; items missing `id` or `symbol` are skipped.

The same search box also calls
`GET https://api.investing.com/api/search/v2/search?q=...&ps=30&rps=30`
(with a `domain-id: www` header) for news/articles and
`GET https://endpoints.investing.com/pd-instruments/v1/instruments?instrument_ids=...`
to refresh quotes for previously found ids; neither is implemented here.

## Exchange lookup

The search payload only contains `exchange_id` and `exchange_short_name`.
`InvestingClient.get_exchanges(exchange_ids)` resolves the full names through
the endpoint the site uses for exchange descriptions:

```text
GET https://endpoints.investing.com/pd-instruments/v1/exchanges
    ?exchange_ids=<id>&exchange_ids=<id>&domain_id=1
```

The endpoint requires no authentication. The response is a JSON array; each
entry carries `id`, `long_name` (e.g. `"Paris Stock Exchange"`), `short_name`,
`country`, `country_id`, `time_zone`, `market_link`, and `crypto`. Entries are
parsed into `Exchange` dataclasses; items missing `id` are skipped. Calling
the endpoint without `exchange_ids` returns HTTP 400.

## HTTP behavior

Requests use a browser-like user agent, `Origin`, `Referer`, and
`X-Requested-With` headers. The client follows redirects and uses the configured
timeout. HTTP 403/429 responses and recognized challenge pages raise
`AuthenticationChallengeError`; other HTTP failures raise
`ConnectorHTTPError`. Unexpected sign-in response data raises
`ConnectorDataError`.

There are no implemented account, portfolio, position, transaction, or cash
endpoints in this package. Instrument search is implemented (see above).
