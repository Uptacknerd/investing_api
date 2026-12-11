"""Tests for Investing.com browser authentication."""

import json

import pytest

import investing_api.client as client_module
from investing_api import (
    AuthenticationChallengeError,
    AuthenticationError,
    InvestingClient,
    LogoutError,
)


class FakeLocator:
    def __init__(self, page, label: str) -> None:
        self.page = page
        self.label = label

    @property
    def last(self):
        return self

    @property
    def first(self):
        return self

    async def click(self) -> None:
        self.page.calls.append(("click", self.label))

    async def fill(self, value: str) -> None:
        self.page.calls.append(("fill", self.label, value))

    async def wait_for(self, *, state: str, timeout: int | None = None) -> None:
        self.page.calls.append(("wait_for", self.label, state))
        if self.label == "Sign out" and not self.page.login_success:
            raise client_module.PlaywrightTimeoutError("sign-in failed")
        if self.label == "Sign In" and not self.page.logout_success:
            raise client_module.PlaywrightTimeoutError("sign-out failed")

    async def inner_text(self) -> str:
        return self.page.body_text


class FakePage:
    def __init__(self, *, login_success: bool, logout_success: bool = True) -> None:
        self.login_success = login_success
        self.logout_success = logout_success
        self.body_text = "CAPTCHA verification required" if not login_success else ""
        self.calls = []

    async def goto(self, url: str, *, wait_until: str) -> None:
        self.calls.append(("goto", url))

    def locator(self, selector: str) -> FakeLocator:
        return FakeLocator(self, selector)

    def get_by_role(self, role: str, *, name: str, exact: bool) -> FakeLocator:
        return FakeLocator(self, name)

    def get_by_text(self, text: str, *, exact: bool) -> FakeLocator:
        return FakeLocator(self, text)


class FakeContext:
    def __init__(self, page: FakePage, storage_state=None) -> None:
        self.page = page
        self.received_storage_state = storage_state

    async def new_page(self) -> FakePage:
        return self.page

    async def storage_state(self) -> dict[str, object]:
        return {"cookies": [{"name": "session", "value": "test-session-secret"}]}


class FakeBrowser:
    def __init__(self, context: FakeContext) -> None:
        self.context = context
        self.closed = False

    async def new_context(self, *, storage_state=None) -> FakeContext:
        self.context.received_storage_state = storage_state
        return self.context

    async def close(self) -> None:
        self.closed = True


class FakeChromium:
    def __init__(self, browser: FakeBrowser) -> None:
        self.browser = browser

    async def launch(self, *, headless: bool) -> FakeBrowser:
        return self.browser


class FakePlaywrightManager:
    def __init__(self, browser: FakeBrowser) -> None:
        self.chromium = FakeChromium(browser)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


def install_fake_browser(monkeypatch, *, login_success: bool, logout_success: bool = True):
    page = FakePage(login_success=login_success, logout_success=logout_success)
    context = FakeContext(page)
    browser = FakeBrowser(context)
    manager = FakePlaywrightManager(browser)
    monkeypatch.setattr(client_module, "async_playwright", lambda: manager)
    return page, context, browser


async def test_login_returns_session_state_and_closes_browser(monkeypatch):
    page, _, browser = install_fake_browser(monkeypatch, login_success=True)

    session = await InvestingClient().login("person@example.com", "example-password")

    assert json.loads(session.storage_state_json) == {
        "cookies": [{"name": "session", "value": "test-session-secret"}]
    }
    assert "test-session-secret" not in repr(session)
    assert ("fill", 'input[data-test="email-input"]', "person@example.com") in page.calls
    assert (
        "fill",
        'input[data-test="password-input"]',
        "example-password",
    ) in page.calls
    assert browser.closed


async def test_login_raises_challenge_error_without_bypassing_challenge(monkeypatch):
    _, _, browser = install_fake_browser(monkeypatch, login_success=False)

    with pytest.raises(AuthenticationChallengeError, match="human verification"):
        await InvestingClient().login("person@example.com", "example-password")

    assert browser.closed


async def test_login_raises_authentication_error_for_rejected_credentials(monkeypatch):
    page, _, _ = install_fake_browser(monkeypatch, login_success=False)
    page.body_text = "Invalid email or password"

    with pytest.raises(AuthenticationError, match="sign-in did not complete"):
        await InvestingClient().login("person@example.com", "example-password")


async def test_logout_uses_session_storage_state_and_closes_browser(monkeypatch):
    _, _, _ = install_fake_browser(monkeypatch, login_success=True)
    session = await InvestingClient().login("person@example.com", "example-password")
    _, context, browser = install_fake_browser(monkeypatch, login_success=True)

    await InvestingClient().logout(session)

    assert context.received_storage_state == json.loads(session.storage_state_json)
    assert browser.closed


async def test_logout_reports_if_sign_out_does_not_complete(monkeypatch):
    _, _, _ = install_fake_browser(
        monkeypatch, login_success=True, logout_success=False
    )
    session = await InvestingClient().login("person@example.com", "example-password")
    _, _, browser = install_fake_browser(
        monkeypatch, login_success=True, logout_success=False
    )

    with pytest.raises(LogoutError, match="sign-out did not complete"):
        await InvestingClient().logout(session)

    assert browser.closed
