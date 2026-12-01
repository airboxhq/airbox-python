from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_BASE_URL = "https://crm.fintelligence.kz/api/v1"
VERSION = "0.1.0"


class AirboxError(Exception):
    """A request the API refused, or one that never reached it.

    ``code`` is the API's own code, such as ``outside_window``, and ``request_id`` is what to quote to support.
    """

    def __init__(self, code: str, message: str, status: int = 0, request_id: Optional[str] = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.request_id = request_id

    def __str__(self) -> str:
        suffix = f" ({self.request_id})" if self.request_id else ""
        return f"{self.code}: {super().__str__()}{suffix}"


class Messages:
    """Send a message to a customer on WhatsApp or Instagram, and read one back with its status."""

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def send(self, *, idempotency_key: Optional[str] = None, **params: Any) -> Dict[str, Any]:
        """Send a text, a template, an image or a voice message.

        Pass the body of ``POST /v1/messages`` as keyword arguments: ``to``, ``channel``, ``type`` and its content.
        The same ``idempotency_key`` never sends twice.
        """
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        return self._client.request("POST", "/messages", params, headers)

    def get(self, id: str) -> Dict[str, Any]:
        """A message by its id, with its current status."""
        return self._client.request("GET", "/messages/" + urllib.parse.quote(id, safe=""))


class Airbox:
    """The Airbox API client. Make it with your API key, then call its resources: ``client.messages.send(...)``."""

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30) -> None:
        key = api_key or os.environ.get("AIRBOX_API_KEY")
        if not key:
            raise ValueError("An API key is required.")
        self._api_key = key
        self._base_url = (base_url or os.environ.get("AIRBOX_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self.messages = Messages(self)

    def request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Send one request and return the decoded answer. Raises ``AirboxError`` when the API refuses it."""
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        request = urllib.request.Request(self._base_url + path, data=data, method=method)
        request.add_header("Authorization", "Bearer " + self._api_key)
        request.add_header("Accept", "application/json")
        request.add_header("User-Agent", "airbox-python/" + VERSION)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        for name, value in (headers or {}).items():
            request.add_header(name, value)

        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return _decode(response.read(), response.status)
        except urllib.error.HTTPError as refused:
            answer = _decode(refused.read(), refused.code, refused=True)
            error = answer.get("error") if isinstance(answer.get("error"), dict) else {}
            raise AirboxError(
                str(error.get("code") or f"http_{refused.code}"),
                str(error.get("message") or "The request failed."),
                refused.code,
                error.get("request_id"),
            ) from None
        except urllib.error.URLError as unreachable:
            raise AirboxError("network_error", str(unreachable.reason)) from None

    def __enter__(self) -> "Airbox":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class _AsyncMessages:
    def __init__(self, messages: Messages) -> None:
        self._messages = messages

    async def send(self, *, idempotency_key: Optional[str] = None, **params: Any) -> Dict[str, Any]:
        return await asyncio.to_thread(self._messages.send, idempotency_key=idempotency_key, **params)

    async def get(self, id: str) -> Dict[str, Any]:
        return await asyncio.to_thread(self._messages.get, id)


class AsyncAirbox:
    """The same client for asyncio: ``async with AsyncAirbox(api_key=...) as client``."""

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30) -> None:
        self._client = Airbox(api_key, base_url=base_url, timeout=timeout)
        self.messages = _AsyncMessages(self._client.messages)

    async def __aenter__(self) -> "AsyncAirbox":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


def _decode(raw: bytes, status: int, refused: bool = False) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        decoded = json.loads(raw)
    except ValueError:
        if refused:
            return {}
        raise AirboxError("invalid_response", "The API did not answer with JSON.", status) from None
    return decoded if isinstance(decoded, dict) else {"data": decoded}
