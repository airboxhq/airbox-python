from __future__ import annotations

import asyncio
import functools
import json
import mimetypes
import os
import uuid
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, BinaryIO, Callable, Dict, List, Optional, Tuple, Union

from ._models import (
    Account,
    ConnectLink,
    ConnectLinkBusiness,
    ConnectLinkLanguage,
    ConnectLinkPhone,
    CreatedWorkspace,
    CurrentWorkspace,
    WorkspaceDetail,
    WorkspaceState,
)
from ._webhooks import Webhooks

DEFAULT_BASE_URL = "https://api.airboxhq.dev/v1"
VERSION = "0.12.0"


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
        """Send any message, the body as the API takes it.

        Pass the body of ``POST /v1/messages`` as keyword arguments: ``to``, ``channel``, ``type`` and its content.
        ``to`` is a phone in E.164 or a WhatsApp ``user_id`` on WhatsApp, and the ``from`` of the customer's message on
        Instagram. The same ``idempotency_key`` never sends twice.
        """
        return self._client.request("POST", "/messages", params, _headers(idempotency_key))

    def send_text(
        self, *, to: str, body: str, channel: str = "auto", idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Send a text message. ``channel="auto"`` replies on the channel the customer last wrote on."""
        params = {"to": to, "channel": channel, "type": "text", "text": {"body": body}}
        return self.send(idempotency_key=idempotency_key, **params)

    def send_image(
        self,
        *,
        to: str,
        url: Optional[str] = None,
        media_id: Optional[str] = None,
        caption: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send an image by ``url`` or by the ``media_id`` of an upload, with an optional caption."""
        content = {**_media_source(url, media_id), **_compact({"caption": caption})}
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="image", image=content)

    def send_video(
        self,
        *,
        to: str,
        url: Optional[str] = None,
        media_id: Optional[str] = None,
        caption: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a video by ``url`` or by the ``media_id`` of an upload, with an optional caption."""
        content = {**_media_source(url, media_id), **_compact({"caption": caption})}
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="video", video=content)

    def send_audio(
        self,
        *,
        to: str,
        url: Optional[str] = None,
        media_id: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send an audio file by ``url`` or by the ``media_id`` of an upload."""
        content = _media_source(url, media_id)
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="audio", audio=content)

    def send_voice(
        self,
        *,
        to: str,
        url: Optional[str] = None,
        media_id: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a voice message by ``url`` or by the ``media_id`` of an upload."""
        content = _media_source(url, media_id)
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="voice", voice=content)

    def send_document(
        self,
        *,
        to: str,
        url: Optional[str] = None,
        media_id: Optional[str] = None,
        filename: Optional[str] = None,
        caption: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a document by ``url`` or by the ``media_id`` of an upload, with the ``filename`` the customer sees."""
        content = {**_media_source(url, media_id), **_compact({"filename": filename, "caption": caption})}
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="document", document=content)

    def send_buttons(
        self,
        *,
        to: str,
        body: str,
        options: List[Dict[str, str]],
        header: Optional[str] = None,
        footer: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a text with up to 3 reply buttons, each ``{"id": ..., "title": ...}``.

        A tap comes back in ``message.received`` as ``button_reply``, with the message it answers in ``reply_to``.
        """
        content = _compact({"header": header, "body": body, "footer": footer, "options": options})
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="buttons", buttons=content)

    def send_list(
        self,
        *,
        to: str,
        body: str,
        button: str,
        sections: List[Dict[str, Any]],
        header: Optional[str] = None,
        footer: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a list that opens from its ``button``, in ``sections`` of ``rows``, up to 10 rows in all.

        A choice comes back as ``list_reply``. WhatsApp only.
        """
        content = _compact({"header": header, "body": body, "footer": footer, "button": button, "sections": sections})
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="list", list=content)

    def send_location(
        self,
        *,
        to: str,
        latitude: float,
        longitude: float,
        name: Optional[str] = None,
        address: Optional[str] = None,
        channel: str = "auto",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a point on the map, with an optional ``name`` and ``address``. WhatsApp only."""
        content = _compact({"latitude": latitude, "longitude": longitude, "name": name, "address": address})
        return self.send(idempotency_key=idempotency_key, to=to, channel=channel, type="location", location=content)

    def get(self, id: str) -> Dict[str, Any]:
        """A message by its id, with its current status."""
        return self._client.request("GET", "/messages/" + urllib.parse.quote(id, safe=""))


def _headers(idempotency_key: Optional[str]) -> Dict[str, str]:
    return {"Idempotency-Key": idempotency_key} if idempotency_key else {}


def _compact(values: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in values.items() if value is not None}


def _query(values: Dict[str, Any]) -> str:
    given = _compact(values)
    return "?" + urllib.parse.urlencode(given, quote_via=urllib.parse.quote) if given else ""


def _media_source(url: Optional[str], media_id: Optional[str]) -> Dict[str, Any]:
    if bool(url) == bool(media_id):
        raise ValueError("Pass either url or media_id.")
    return _compact({"url": url, "media_id": media_id})


FileInput = Union[bytes, bytearray, str, "os.PathLike[str]", BinaryIO]


class Templates:
    """The approved WhatsApp templates, and sending one outside the 24 hour window."""

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def list(self) -> List[Dict[str, Any]]:
        """Every template of the account."""
        return self._client.request("GET", "/templates").get("data", [])

    def send(
        self,
        name: str,
        *,
        to: str,
        language: str,
        parameters: Optional[Union[List[str], Dict[str, str]]] = None,
        channel: str = "whatsapp",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a template. ``parameters`` is a list (positional placeholders) or a dict (named ones)."""
        template = {"name": name, "language": language, **_compact({"parameters": parameters})}
        body = {"to": to, "channel": channel, "type": "template", "template": template}
        return self._client.request("POST", "/messages", body, _headers(idempotency_key))


class Media:
    """Upload a file to send later, or download one a customer sent."""

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def upload(
        self,
        file: FileInput,
        *,
        channel: str = "whatsapp",
        filename: Optional[str] = None,
        content_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Upload bytes, a file path or a binary file object. The answer has the ``id`` to send it with."""
        content, name = _read_file(file, filename)
        kind = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        boundary = "airbox-" + uuid.uuid4().hex
        body = _multipart(boundary, {"channel": channel}, ("file", name, kind, content))
        return self._client.request(
            "POST", "/media", content=body, content_type="multipart/form-data; boundary=" + boundary
        )

    def download(self, id: str) -> bytes:
        """The bytes of a media file by its id."""
        return self._client.request("GET", "/media/" + urllib.parse.quote(id, safe=""), raw=True)


class Contacts:
    """Look up customers, read a conversation, and record a customer's consent to be messaged."""

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def list(
        self, phone: Optional[str] = None, limit: Optional[int] = None, after: Optional[str] = None
    ) -> Dict[str, Any]:
        """A page of contacts, ``{"data": [...], "has_more": ...}``.

        Filter by ``phone`` (E.164), size the page with ``limit`` (1 to 100) and pass the ``id`` of the last
        contact as ``after`` for the next page. Params left as ``None`` are not sent.
        """
        return self._client.request("GET", "/contacts" + _query({"phone": phone, "limit": limit, "after": after}))

    def get(self, id: str) -> Dict[str, Any]:
        """A contact by its id."""
        return self._client.request("GET", "/contacts/" + urllib.parse.quote(id, safe=""))

    def list_messages(
        self, id: str, limit: Optional[int] = None, after: Optional[str] = None
    ) -> Dict[str, Any]:
        """A page of the contact's conversation, newest first, ``{"data": [...], "has_more": ...}``.

        Each message has a ``direction``, ``inbound`` or ``outbound``. Pass the ``id`` of the last message as
        ``after`` for the next page.
        """
        path = "/contacts/" + urllib.parse.quote(id, safe="") + "/messages"
        return self._client.request("GET", path + _query({"limit": limit, "after": after}))

    def grant_consent(self, phone: str) -> Dict[str, Any]:
        """Record that the customer agreed to be messaged."""
        return self._client.request("POST", _consent_path(phone))

    def withdraw_consent(self, phone: str) -> Dict[str, Any]:
        """Record that the customer withdrew consent."""
        return self._client.request("DELETE", _consent_path(phone))


class Channels:
    """The channels connected to the account."""

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def list(self) -> List[Dict[str, Any]]:
        """Every channel of the account."""
        return self._client.request("GET", "/channels").get("data", [])


class Test:
    """Simulate a customer writing to you. Only a test key may call it."""

    __test__ = False

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def inbound(self, **params: Any) -> Dict[str, Any]:
        """Simulate an inbound message: ``text={"body": ...}``, optional ``name``, ``type`` and ``caption``.

        With ``type="button_reply"`` and ``button_reply={"id": ..., "title": ...}`` it taps the last buttons the test
        key sent that number. ``list_reply`` and ``location`` work the same way.

        ``type="reaction"`` with ``reaction={"message_id": ..., "emoji": ..., "action": "added"}`` answers a reaction,
        ``type="edit"`` with ``edit={"message_id": ..., "text": ...}`` an edit, and ``reply_to={"type": "story",
        "id": ..., "url": ...}`` on a text makes it a reply to an Instagram story.

        ``from`` is a Python keyword, so pass it as ``from_="+77011234567"`` or ``**{"from": "+77011234567"}``. It takes a
        phone in E.164 or a WhatsApp ``user_id`` such as ``KZ.13491208655302741918``.
        """
        if "from_" in params:
            params["from"] = params.pop("from_")
        return self._client.request("POST", "/test/inbound", params)



class ConnectLinks:
    """The connect link of the workspace: one page where a client connects WhatsApp and Instagram."""

    def __init__(self, client: "_Http") -> None:
        self._client = client

    def create(
        self,
        *,
        language: Optional[ConnectLinkLanguage] = None,
        phone: Optional[ConnectLinkPhone] = None,
        business: Optional[ConnectLinkBusiness] = None,
        idempotency_key: Optional[str] = None,
    ) -> ConnectLink:
        """Make the link and replace the open one. A live key only.

        The same ``idempotency_key`` within 24 hours returns the first link. Params you leave out are not sent.
        """
        body = _compact({"language": language, "phone": phone, "business": business})
        return self._client.request("POST", "/connect_link", body, _headers(idempotency_key))

    def get(self) -> ConnectLink:
        """The open link with the channels already connected through it. ``not_found`` when none is open."""
        return self._client.request("GET", "/connect_link")

    def revoke(self) -> None:
        """Close the open link. Channels already connected stay. Asking again changes nothing."""
        self._client.request("DELETE", "/connect_link")


class Workspace:
    """The workspace the key works in."""

    def __init__(self, client: "Airbox") -> None:
        self._client = client

    def get(self) -> CurrentWorkspace:
        """The workspace and the steps left before it goes live."""
        return self._client.request("GET", "/workspace")


class AccountConnectLinks:
    """The connect link of one of the account's workspaces. No live key is needed first."""

    def __init__(self, client: "AirboxAccount") -> None:
        self._client = client

    def create(
        self,
        workspace_id: str,
        *,
        language: Optional[ConnectLinkLanguage] = None,
        phone: Optional[ConnectLinkPhone] = None,
        business: Optional[ConnectLinkBusiness] = None,
        idempotency_key: Optional[str] = None,
    ) -> ConnectLink:
        """Make the workspace's link and replace the open one, with the params of ``client.connect_link.create``."""
        body = _compact({"language": language, "phone": phone, "business": business})
        return self._client.request("POST", _connect_link_path(workspace_id), body, _headers(idempotency_key))

    def get(self, workspace_id: str) -> ConnectLink:
        """The workspace's open link. ``not_found`` when none is open."""
        return self._client.request("GET", _connect_link_path(workspace_id))

    def revoke(self, workspace_id: str) -> None:
        """Close the workspace's open link. Asking again changes nothing."""
        self._client.request("DELETE", _connect_link_path(workspace_id))


class Workspaces:
    """The workspaces the account runs on the API plan."""

    def __init__(self, client: "AirboxAccount") -> None:
        self._client = client

    def list(self) -> List[WorkspaceState]:
        """Every workspace of the account with what is left before it goes live."""
        return self._client.request("GET", "/account/workspaces").get("data", [])

    def get(self, id: str) -> WorkspaceDetail:
        """One workspace with its channels. ``workspace_not_found`` for any other workspace."""
        return self._client.request("GET", "/account/workspaces/" + urllib.parse.quote(id, safe=""))

    def create(self, name: str, *, idempotency_key: Optional[str] = None) -> CreatedWorkspace:
        """Make a workspace for a new client.

        The answer's ``keys`` holds the workspace's ``live`` and ``test`` keys, shown this once. A retry with the same
        ``idempotency_key`` and name makes no second workspace and answers it without ``keys``, so keep the keys from
        the first answer.
        """
        return self._client.request("POST", "/account/workspaces", {"name": name}, _headers(idempotency_key))


class _Http:
    """Sends the requests of a client."""

    def __init__(self, key: str, base_url: Optional[str], timeout: float) -> None:
        self._api_key = key
        self._base_url = (base_url or os.environ.get("AIRBOX_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        content: Optional[bytes] = None,
        content_type: Optional[str] = None,
        raw: bool = False,
    ) -> Any:
        """Send one request and return the decoded answer. Raises ``AirboxError`` when the API refuses it.

        ``body`` is sent as JSON. ``content`` and ``content_type`` send ready bytes instead, such as a multipart
        body. ``raw=True`` asks for any type and returns the answer's bytes as they are.
        """
        if content is not None:
            data, kind = content, content_type
        elif body is not None:
            data, kind = json.dumps(body, ensure_ascii=False).encode(), "application/json"
        else:
            data, kind = None, None
        request = urllib.request.Request(self._base_url + path, data=data, method=method)
        request.add_header("Authorization", "Bearer " + self._api_key)
        request.add_header("Accept", "*/*" if raw else "application/json")
        request.add_header("User-Agent", "airbox-python/" + VERSION)
        if data is not None and kind:
            request.add_header("Content-Type", kind)
        for name, value in (headers or {}).items():
            request.add_header(name, value)

        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                answer = response.read()
                return answer if raw else _decode(answer, response.status)
        except urllib.error.HTTPError as refused:
            answer = _decode(refused.read(), refused.code, refused=True)
            refused.close()
            error = answer.get("error") if isinstance(answer.get("error"), dict) else {}
            raise AirboxError(
                str(error.get("code") or f"http_{refused.code}"),
                str(error.get("message") or "The request failed."),
                refused.code,
                error.get("request_id"),
            ) from None
        except urllib.error.URLError as unreachable:
            raise AirboxError("network_error", str(unreachable.reason)) from None

    def __enter__(self) -> "_Http":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class Airbox(_Http):
    """The Airbox API client. Make it with your API key, then call its resources: ``client.messages.send(...)``."""

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30) -> None:
        key = api_key or os.environ.get("AIRBOX_API_KEY")
        if not key:
            raise ValueError("An API key is required.")
        if key.startswith("abx_acct_"):
            raise ValueError("This is an account key. Use AirboxAccount for an account key.")
        super().__init__(key, base_url, timeout)
        self.messages = Messages(self)
        self.templates = Templates(self)
        self.media = Media(self)
        self.contacts = Contacts(self)
        self.channels = Channels(self)
        self.connect_link = ConnectLinks(self)
        self.workspace = Workspace(self)
        self.test = Test(self)
        self.webhooks = Webhooks()

    def __enter__(self) -> "Airbox":
        return self


class AirboxAccount(_Http):
    """The Airbox account client. Make it with an account key, ``abx_acct_...``, to set up workspaces.

    It sends no messages: use ``Airbox`` with a workspace key for that. The key defaults to ``AIRBOX_ACCOUNT_KEY``.
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30) -> None:
        key = api_key or os.environ.get("AIRBOX_ACCOUNT_KEY")
        if not key:
            raise ValueError("An account key is required.")
        if key.startswith(("abx_live_", "abx_test_")):
            raise ValueError("This is a workspace key. Use Airbox for a workspace key.")
        super().__init__(key, base_url, timeout)
        self.workspaces = Workspaces(self)
        self.connect_link = AccountConnectLinks(self)

    def get(self) -> Account:
        """The account: its id, name, how many workspaces it runs on the API plan and its webhook."""
        return self.request("GET", "/account")

    def __enter__(self) -> "AirboxAccount":
        return self


class _AsyncResource:
    """Wraps a sync resource: each public method becomes a coroutine that runs in a worker thread."""

    def __init__(self, resource: Any) -> None:
        self._resource = resource

    def __getattr__(self, name: str) -> Callable[..., Any]:
        method = getattr(self._resource, name)
        if name.startswith("_") or not callable(method):
            raise AttributeError(name)

        @functools.wraps(method)
        async def call(*args: Any, **kwargs: Any) -> Any:
            return await asyncio.to_thread(method, *args, **kwargs)

        return call


class AsyncAirbox:
    """The same client for asyncio: ``async with AsyncAirbox(api_key=...) as client``.

    Every resource and call of ``Airbox`` is here, awaited: ``await client.templates.list()``.
    ``client.webhooks.verify`` does no I/O, so it is called without ``await``.
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30) -> None:
        self._client = Airbox(api_key, base_url=base_url, timeout=timeout)
        self.messages = _AsyncResource(self._client.messages)
        self.templates = _AsyncResource(self._client.templates)
        self.media = _AsyncResource(self._client.media)
        self.contacts = _AsyncResource(self._client.contacts)
        self.channels = _AsyncResource(self._client.channels)
        self.connect_link = _AsyncResource(self._client.connect_link)
        self.workspace = _AsyncResource(self._client.workspace)
        self.test = _AsyncResource(self._client.test)
        self.webhooks = self._client.webhooks

    async def __aenter__(self) -> "AsyncAirbox":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


class AsyncAirboxAccount:
    """The account client for asyncio: ``async with AsyncAirboxAccount(api_key=...) as account``.

    Every resource and call of ``AirboxAccount`` is here, awaited: ``await account.workspaces.list()``.
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30) -> None:
        self._client = AirboxAccount(api_key, base_url=base_url, timeout=timeout)
        self.workspaces = _AsyncResource(self._client.workspaces)
        self.connect_link = _AsyncResource(self._client.connect_link)

    async def get(self) -> Account:
        """The account, as ``AirboxAccount.get``."""
        return await asyncio.to_thread(self._client.get)

    async def __aenter__(self) -> "AsyncAirboxAccount":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


def _connect_link_path(workspace_id: str) -> str:
    return "/account/workspaces/" + urllib.parse.quote(workspace_id, safe="") + "/connect_link"


def _consent_path(phone: str) -> str:
    return "/contacts/" + urllib.parse.quote(phone, safe="") + "/consent"


def _read_file(file: FileInput, filename: Optional[str]) -> Tuple[bytes, str]:
    if isinstance(file, (bytes, bytearray)):
        return bytes(file), filename or "file"
    if isinstance(file, (str, os.PathLike)):
        with open(file, "rb") as handle:
            return handle.read(), filename or os.path.basename(os.fspath(file))
    name = getattr(file, "name", None)
    guessed = os.path.basename(name) if isinstance(name, str) else None
    return file.read(), filename or guessed or "file"


def _multipart(boundary: str, fields: Dict[str, str], file: Tuple[str, str, str, bytes]) -> bytes:
    lines: List[bytes] = []
    for key, value in fields.items():
        lines += [
            b"--" + boundary.encode(),
            f'Content-Disposition: form-data; name="{_quote(key)}"'.encode(),
            b"",
            value.encode(),
        ]
    field, filename, kind, content = file
    lines += [
        b"--" + boundary.encode(),
        f'Content-Disposition: form-data; name="{_quote(field)}"; filename="{_quote(filename)}"'.encode(),
        f"Content-Type: {kind}".encode(),
        b"",
        content,
        b"--" + boundary.encode() + b"--",
        b"",
    ]
    return b"\r\n".join(lines)


def _quote(value: str) -> str:
    return value.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")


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
