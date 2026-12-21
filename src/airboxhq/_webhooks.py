from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Mapping, Optional, TypedDict, Union



class WebhookVerificationError(Exception):
    """A webhook that did not verify: a header is missing, the time is stale or no signature matches.

    Answer 400 to the call.
    """


InboundMessage = TypedDict(
    "InboundMessage",
    {
        "id": str,
        "contact_id": str,
        "from": Optional[str],
        "user_id": Optional[str],
        "username": Optional[str],
        "name": Optional[str],
        "channel": str,
        "type": str,
        "text": Dict[str, str],
        "voice": Dict[str, Any],
        "audio": Dict[str, Any],
        "image": Dict[str, Any],
        "video": Dict[str, Any],
        "document": Dict[str, Any],
        "location": Dict[str, Any],
        "button_reply": Dict[str, Any],
        "list_reply": Dict[str, Any],
        "reply_to": Optional[Dict[str, Optional[str]]],
        "edited_at": Optional[str],
        "received_at": str,
        "free_text_until": Optional[str],
    },
    total=False,
)
"""A message the customer sent: the ``data`` of ``message.received``. ``type`` names the key that holds it.

Files come under ``voice``, ``audio``, ``image``, ``video`` or ``document``. A tap on a button comes as
``button_reply`` and a choice in a list as ``list_reply``, each with the ``reply_to`` it answers. A document, a
location, a tap and a choice keep a label or title in ``text["body"]`` too.

``from`` is ``None`` for a WhatsApp customer whose number Meta does not show. Answer them with their ``user_id`` in
``to``. ``username`` is their username without the @, ``None`` when they have none.

``reply_to`` is ``None`` or the Instagram story the message answers, ``{"type": "story", "id": ..., "url": ...}`` with
``url`` ``None`` when Meta sent none. ``edited_at`` is when the customer last edited the message, ``None`` when they
never did, and ``text`` then holds the new text.
"""


Reaction = TypedDict(
    "Reaction",
    {
        "message_id": Optional[str],
        "contact_id": str,
        "from": Optional[str],
        "user_id": Optional[str],
        "username": Optional[str],
        "channel": str,
        "emoji": str,
        "action": Literal["added", "removed"],
        "reacted_at": str,
    },
)
"""A customer reacted to a message or took the reaction back: the ``data`` of ``message.reaction``.

``message_id`` is ``None`` when the message is not one we have. ``emoji`` is empty for a reaction taken back.
"""


Edit = TypedDict(
    "Edit",
    {
        "id": str,
        "contact_id": str,
        "from": Optional[str],
        "user_id": Optional[str],
        "username": Optional[str],
        "channel": str,
        "text": str,
        "edit_count": int,
        "edited_at": str,
    },
)
"""A customer edited a message: the ``data`` of ``message.edited``. ``id`` is the message that was edited and ``text``
the new text."""


class Message(TypedDict, total=False):
    """A message of the workspace with its status: the ``data`` of ``message.status`` and ``message.refused``."""

    id: str
    to: Optional[str]
    user_id: Optional[str]
    username: Optional[str]
    contact_id: Optional[str]
    channel: str
    type: str
    status: str
    error: Optional[Dict[str, Any]]
    sent_by: Optional[str]
    created_at: str
    sent_at: Optional[str]
    delivered_at: Optional[str]
    read_at: Optional[str]


class Channel(TypedDict, total=False):
    """A channel with its status, limits and rules: the ``data`` of ``channel.updated``."""

    channel: str
    status: str
    disconnect_reason: Optional[str]
    sends_to: Optional[str]
    account: Optional[Dict[str, Any]]
    quality: Optional[str]
    limits: Dict[str, Optional[int]]
    health: Optional[Dict[str, Any]]
    rules: Dict[str, Any]
    alerts: List[Any]


class WebhookTestData(TypedDict):
    """The ``data`` of ``webhook.test``."""

    message: str


WebhookMode = Literal["test", "live"]
"""``test`` for the simulator and the test event, ``live`` for real channels, so one address can hear both. ``mode`` is
``None`` on events sent before 12 December 2026."""


@dataclass(frozen=True)
class WebhookEvent:
    """A verified webhook event. ``data`` is as the API sent it, typed by the subclass of the event's ``type``.

    A ``type`` this version does not know comes back as this class, with ``data`` untouched. ``id`` is the event's
    ``webhook-id``, the same on every retry, so skip an id you have handled.
    """

    type: str
    timestamp: str
    workspace: Dict[str, str]
    data: Any
    mode: Optional[WebhookMode] = None
    id: str = ""


@dataclass(frozen=True)
class MessageReceivedEvent(WebhookEvent):
    """A customer wrote to you. ``data`` is an ``InboundMessage``."""

    data: InboundMessage


@dataclass(frozen=True)
class MessageReactionEvent(WebhookEvent):
    """A customer reacted to a message. ``data`` is a ``Reaction``."""

    data: Reaction


@dataclass(frozen=True)
class MessageEditedEvent(WebhookEvent):
    """A customer edited a message. ``data`` is an ``Edit``."""

    data: Edit


@dataclass(frozen=True)
class MessageStatusEvent(WebhookEvent):
    """A message of the workspace changed status. ``data`` is a ``Message``."""

    data: Message


@dataclass(frozen=True)
class MessageRefusedEvent(WebhookEvent):
    """A message was refused. ``data`` is a ``Message``."""

    data: Message


@dataclass(frozen=True)
class ChannelUpdatedEvent(WebhookEvent):
    """A channel changed. ``data`` is a ``Channel``, as ``channels.list`` returns it."""

    data: Channel


@dataclass(frozen=True)
class WebhookTestEvent(WebhookEvent):
    """Sent when you test the webhook address. ``data`` is ``{"message": str}``."""

    data: WebhookTestData


_EVENTS = {
    "message.received": MessageReceivedEvent,
    "message.reaction": MessageReactionEvent,
    "message.edited": MessageEditedEvent,
    "message.status": MessageStatusEvent,
    "message.refused": MessageRefusedEvent,
    "channel.updated": ChannelUpdatedEvent,
    "webhook.test": WebhookTestEvent,
}


def verify_webhook(
    payload: Union[bytes, bytearray, str],
    headers: Mapping[str, Any],
    secret: Optional[str] = None,
    *,
    tolerance: int = 300,
) -> WebhookEvent:
    """Check a webhook's Standard Webhooks signature and return the typed event.

    Pass the raw body exactly as received, never re-encoded JSON. ``headers`` is any mapping, such as
    ``request.headers``, and names may be in any case. ``secret`` is the ``whsec_`` signing secret and defaults to
    ``AIRBOX_WEBHOOK_SECRET``. ``tolerance`` is how many seconds the timestamp may be off your clock. It needs no API
    key.

    Raises ``WebhookVerificationError`` when the webhook is not genuine or not fresh, and ``ValueError`` when no valid
    secret is set.
    """
    key = _key(secret)
    id_ = _header(headers, "webhook-id")
    timestamp = _header(headers, "webhook-timestamp")
    signatures = _header(headers, "webhook-signature")

    if not id_ or not signatures or not re.fullmatch(r"[0-9]+", timestamp):
        raise WebhookVerificationError("The webhook headers are missing or malformed.")

    if abs(time.time() - int(timestamp)) > tolerance:
        raise WebhookVerificationError("The webhook timestamp is outside the tolerance.")

    body = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
    expected = hmac.new(key, f"{id_}.{timestamp}.".encode("utf-8") + body, hashlib.sha256).digest()
    genuine = False

    for candidate in signatures.split(" "):
        version, _, signature = candidate.partition(",")
        decoded = _base64(signature)
        if version == "v1" and decoded is not None and hmac.compare_digest(expected, decoded):
            genuine = True

    if not genuine:
        raise WebhookVerificationError("No webhook signature matches.")

    try:
        event = json.loads(body)
    except ValueError:
        raise WebhookVerificationError("The webhook body is not JSON.") from None

    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise WebhookVerificationError("The webhook body is not an event.")

    kind = _EVENTS.get(event["type"], WebhookEvent)
    mode = event.get("mode") if event.get("mode") in ("test", "live") else None
    return kind(event["type"], str(event.get("timestamp", "")), event.get("workspace") or {}, event.get("data"), mode, id_)


class Webhooks:
    """Check the webhooks Airbox sends you."""

    def verify(
        self,
        payload: Union[bytes, bytearray, str],
        headers: Mapping[str, Any],
        secret: Optional[str] = None,
        *,
        tolerance: int = 300,
    ) -> WebhookEvent:
        """The same as ``verify_webhook``."""
        return verify_webhook(payload, headers, secret, tolerance=tolerance)


def _key(secret: Optional[str]) -> bytes:
    value = secret or os.environ.get("AIRBOX_WEBHOOK_SECRET")
    if not value:
        raise ValueError("Set AIRBOX_WEBHOOK_SECRET to the signing secret of your webhook, it starts with whsec_.")
    key = _base64(value[6:] if value.startswith("whsec_") else value)
    if not key:
        raise ValueError(
            "The webhook signing secret is not valid. Copy it again from the Airbox area, it starts with whsec_."
        )
    return key


def _base64(text: str) -> Optional[bytes]:
    try:
        return base64.b64decode(text.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError):
        return None


def _header(headers: Mapping[str, Any], name: str) -> str:
    for key, value in headers.items():
        if str(key).lower() == name:
            if isinstance(value, (list, tuple)):
                value = value[0] if value else ""
            if isinstance(value, (bytes, bytearray)):
                value = bytes(value).decode("latin-1")
            return "" if value is None else str(value)
    return ""
