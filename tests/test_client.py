"""Tests for Investing.com HTTP authentication."""

import json
from typing import ClassVar

import httpx
import investing_api.client as client_module
import pytest
from investing_api import (
    AuthenticationChallengeError,
    AuthenticationError,
    InvestingClient,
    InvestingSession,
    LogoutError,
)


class FakeResponse:
    def __init__(
        self,
        *,
        json_data=None,
        text="",
        status_code=200,
    ) -> None:
        self._json_data = json_data
        self.text = text
        self.status_code = status_code

    @property
    def is_error(self) -> bool:
        return self.status_code >= 400

    def json(self):
        if self._json_data is None:
            raise ValueError("no JSON")
        return self._json_data

    def raise_for_status(self) -> None:
        if self.is_error:
            request = httpx.Request("GET", "https://www.investing.com/")
            raise httpx.HTTPStatusError(
                "error", request=request, response=httpx.Response(self.status_code)
            )


class FakeAsyncClient:
    instances: ClassVar[list["FakeAsyncClient"]] = []

    def __init__(self, *, responses=None, cookies=None, **kwargs) -> None:
        self.responses = list(responses or [])
        self.cookies = cookies or httpx.Cookies()
        self.init_kwargs = kwargs
        self.requests = []
        FakeAsyncClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def get(self, url, **kwargs):
        self.requests.append(("get", url, kwargs))
        return self.responses.pop(0)

    async def post(self, url, **kwargs):
        self.requests.append(("post", url, kwargs))
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def _reset_instances():
    FakeAsyncClient.instances = []
    yield
    FakeAsyncClient.instances = []


def install_fake_http(monkeypatch, *, responses, cookies=None):
    def create_client(**kwargs):
        client_cookies = kwargs.pop("cookies", None) or cookies or httpx.Cookies()
        return FakeAsyncClient(
            responses=responses,
            cookies=client_cookies,
            **kwargs,
        )

    monkeypatch.setattr(client_module.httpx, "AsyncClient", create_client)


async def test_login_returns_session_and_keeps_credentials_private(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[
            FakeResponse(),
            FakeResponse(),
            FakeResponse(json_data={"response": "ok"}),
        ],
        cookies=httpx.Cookies({"ses_id": "test-session-secret"}),
    )

    investing_client = InvestingClient()
    outcome = await investing_client.login("person@example.com", "example-password")

    assert outcome.status.value == "success"
    assert investing_client.session is not None
    assert "test-session-secret" not in repr(investing_client.session)
    client = FakeAsyncClient.instances[0]
    post_request = next(request for request in client.requests if request[0] == "post")
    assert post_request[2]["files"]["email"] == (None, "person@example.com")
    assert post_request[2]["files"]["password"] == (None, "example-password")


async def test_login_raises_challenge_error(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[
            FakeResponse(),
            FakeResponse(),
            FakeResponse(text="CAPTCHA verification required", status_code=403),
        ],
    )

    with pytest.raises(AuthenticationChallengeError, match="human verification"):
        await InvestingClient().login("person@example.com", "example-password")


async def test_login_raises_authentication_error_for_rejected_credentials(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[
            FakeResponse(),
            FakeResponse(),
            FakeResponse(json_data={"response": "error", "msg": "invalid_password"}),
        ],
    )

    with pytest.raises(AuthenticationError, match="rejected"):
        await InvestingClient().login("person@example.com", "example-password")


async def test_logout_uses_session_cookies(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[FakeResponse()],
    )
    session = InvestingSession(
        cookies_json=json.dumps([{"name": "ses_id", "value": "test-session"}]),
        auth_response_json="{}",
    )

    await InvestingClient().logout(session)

    client = FakeAsyncClient.instances[0]
    assert client.cookies.get("ses_id") == "test-session"
    assert client.requests[0][0] == "get"


async def test_logout_reports_http_failure(monkeypatch):
    install_fake_http(
        monkeypatch,
        responses=[FakeResponse(status_code=500)],
    )
    session = InvestingSession(
        cookies_json=json.dumps([{"name": "ses_id", "value": "test-session"}]),
        auth_response_json="{}",
    )

    with pytest.raises(LogoutError, match="sign-out request failed"):
        await InvestingClient().logout(session)
