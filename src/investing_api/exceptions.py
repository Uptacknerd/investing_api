"""Exceptions raised by the Investing.com client."""

from connectors_contract import AuthenticationError as ContractAuthenticationError
from connectors_contract import (
    CaptchaRequiredError,
    ConnectorError,
    ConnectorHTTPError,
)


class InvestingAPIError(ConnectorError):
    """Base exception for Investing.com client failures."""


class AuthenticationError(InvestingAPIError, ContractAuthenticationError):
    """Sign-in did not complete successfully."""


class AuthenticationChallengeError(AuthenticationError, CaptchaRequiredError):
    """The site requires a human verification step to continue."""


class LogoutError(InvestingAPIError, ConnectorHTTPError):
    """Sign-out did not complete successfully."""
