# investing-api

Async Python client for Investing.com authentication and instrument search.
The package implements sign-in, sign-out, and instrument search (by name,
symbol, or ISIN); portfolio operations are not supported.

## Documentation

- [Library usage](docs/usage/README.md): login, session handling, logout,
  search, and error behavior.
- [Implemented Investing.com endpoints](docs/endpoints/README.md): endpoint
  sequence, request shape, and response handling.

## Install

```bash
pip install -e .
```

Investing.com does not document these endpoints as a public API. Their behavior
may change, and the site may require browser verification. Treat session data
as credentials; never log or commit it.
