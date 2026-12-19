# TODO

## Quality control - 2027-01-01

- [ ] Reduce `InvestingClient.login` (17), `_parse_instrument` (15), and the complex search test (13).
- [ ] Split `src/investing_api/client.py` (436 lines) if additional 2FA/session restoration methods continue to be added.
- [x] Ruff and Vulture pass locally; the reported parameters are contract/interface arguments.
- [ ] Update the 5 obsolete Playwright tests that expect `async_playwright` even though the client uses `httpx`.
