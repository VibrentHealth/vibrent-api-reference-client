"""
Tests for retrying API requests that are answered with 503 Service Unavailable.

The API returns 503 with a Retry-After header when the export service is briefly unavailable (for example
while it restarts) and the request was not accepted. The client waits for Retry-After and retries, so a batch
of export requests survives the outage. No other error is retried: after a 500 or a timeout the request may
already have been processed, and a retry could create a duplicate export.
"""

import logging
import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from vibrent_api_client.core import client as client_module
from vibrent_api_client.core.auth import VibrentHealthAPIError
from vibrent_api_client.core.client import VibrentHealthAPIClient

UNAVAILABLE_BODY = (
    '{"code":503,"status":"error","message":"The export service is temporarily unavailable. '
    'Your request was not accepted. Please retry after the time given in the Retry-After header.","data":null}'
)


class StubAuthManager:
    def __init__(self):
        self.calls = 0

    def get_valid_token(self):
        self.calls += 1
        return f"token-{self.calls}"


def make_response(status, body="{}", headers=None):
    response = requests.Response()
    response.status_code = status
    response._content = body.encode("utf-8")
    response.headers.update(headers or {})
    response.url = "https://api.example.com/api/ext/export/ehr/1/request"
    return response


@pytest.fixture
def api_client():
    """A client with defaults (5 retries, 120 s max wait) and no real sleeping."""
    api = VibrentHealthAPIClient.__new__(VibrentHealthAPIClient)
    api.auth_manager = StubAuthManager()
    api.logger = logging.getLogger("test")
    api.base_url = "https://api.example.com"
    api.timeout = 30
    api.debug_logging = False
    api.max_retries_on_unavailable = 5
    api.max_retry_wait = 120
    api.sleeps = []
    api._sleep = api.sleeps.append
    return api


@pytest.fixture
def responses(monkeypatch):
    """Queue of responses returned by requests.request, plus a record of the calls made."""
    queue, calls = [], []

    def fake_request(method, url, timeout=None, **kwargs):
        calls.append({"method": method, "url": url, "auth": kwargs["headers"]["Authorization"]})
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(client_module.requests, "request", fake_request)
    return queue, calls


def test_503_is_retried_after_retry_after_and_the_next_response_is_returned(api_client, responses):
    queue, calls = responses
    queue += [make_response(503, UNAVAILABLE_BODY, {"Retry-After": "60"}),
              make_response(200, '{"exportId":"run-1"}')]

    response = api_client._make_request("POST", "/api/ext/export/ehr/1/request", json={})

    assert response.json() == {"exportId": "run-1"}
    assert len(calls) == 2
    assert api_client.sleeps == [60]


def test_token_is_fetched_again_for_each_attempt(api_client, responses):
    queue, calls = responses
    queue += [make_response(503, UNAVAILABLE_BODY, {"Retry-After": "1"}), make_response(200)]

    api_client._make_request("POST", "/x", json={})

    assert [c["auth"] for c in calls] == ["Bearer token-1", "Bearer token-2"]


def test_503_that_outlasts_all_retries_raises_with_the_service_message(api_client, responses):
    queue, calls = responses
    queue += [make_response(503, UNAVAILABLE_BODY, {"Retry-After": "60"}) for _ in range(6)]

    with pytest.raises(VibrentHealthAPIError) as error:
        api_client._make_request("POST", "/x", json={})

    assert len(calls) == 6  # first attempt + 5 retries
    assert api_client.sleeps == [60] * 5
    assert "503" in str(error.value)
    assert "temporarily unavailable" in str(error.value)


def test_retry_after_is_capped_at_max_retry_wait(api_client, responses):
    queue, _ = responses
    queue += [make_response(503, headers={"Retry-After": "3600"}), make_response(200)]

    api_client._make_request("GET", "/x")

    assert api_client.sleeps == [120]


def test_missing_or_invalid_retry_after_uses_the_default_wait(api_client, responses):
    queue, _ = responses
    queue += [make_response(503), make_response(503, headers={"Retry-After": "soon"}), make_response(200)]

    api_client._make_request("GET", "/x")

    assert api_client.sleeps == [60, 60]


def test_retry_after_as_an_http_date_is_supported(api_client, responses):
    queue, _ = responses
    retry_at = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True)
    queue += [make_response(503, headers={"Retry-After": retry_at}), make_response(200)]

    api_client._make_request("GET", "/x")

    assert len(api_client.sleeps) == 1
    assert 25 <= api_client.sleeps[0] <= 30


def test_500_is_not_retried(api_client, responses):
    queue, calls = responses
    queue += [make_response(500, '{"code":500,"status":"error","message":"There was a problem"}')]

    with pytest.raises(VibrentHealthAPIError):
        api_client._make_request("POST", "/x", json={})

    assert len(calls) == 1
    assert api_client.sleeps == []


def test_timeout_is_not_retried(api_client, responses):
    # The request may have been processed before the response was lost; a retry could duplicate the export.
    queue, calls = responses
    queue += [requests.exceptions.ReadTimeout("Read timed out")]

    with pytest.raises(VibrentHealthAPIError):
        api_client._make_request("POST", "/x", json={})

    assert len(calls) == 1
    assert api_client.sleeps == []


def test_retries_can_be_turned_off(api_client, responses):
    api_client.max_retries_on_unavailable = 0
    queue, calls = responses
    queue += [make_response(503, UNAVAILABLE_BODY, {"Retry-After": "60"})]

    with pytest.raises(VibrentHealthAPIError):
        api_client._make_request("POST", "/x", json={})

    assert len(calls) == 1
    assert api_client.sleeps == []


def test_retry_settings_are_read_from_the_api_config(monkeypatch):
    class StubConfig:
        def get(self, key, default=None):
            return {"environment.default": "test",
                    "api": {"timeout": 30, "max_retries_on_unavailable": 2, "max_retry_wait": 90}}.get(key, default)

        def get_environment_config(self, environment):
            return {"base_url": "https://api.example.com"}

    monkeypatch.setattr(client_module, "AuthenticationManager", lambda config, env: StubAuthManager())

    api = VibrentHealthAPIClient(StubConfig())

    assert api.max_retries_on_unavailable == 2
    assert api.max_retry_wait == 90


def test_retry_settings_default_when_not_configured(monkeypatch):
    class StubConfig:
        def get(self, key, default=None):
            return {"environment.default": "test", "api": {"timeout": 30}}.get(key, default)

        def get_environment_config(self, environment):
            return {"base_url": "https://api.example.com"}

    monkeypatch.setattr(client_module, "AuthenticationManager", lambda config, env: StubAuthManager())

    api = VibrentHealthAPIClient(StubConfig())

    assert api.max_retries_on_unavailable == 5
    assert api.max_retry_wait == 120
