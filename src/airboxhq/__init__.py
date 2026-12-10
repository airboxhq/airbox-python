"""Python SDK for the Airbox API: WhatsApp and Instagram messages through one REST API."""

from ._client import (
    Airbox,
    AirboxError,
    AsyncAirbox,
    Channels,
    Contacts,
    Media,
    Messages,
    Templates,
    Test,
)
from ._webhooks import (
    Channel,
    ChannelUpdatedEvent,
    InboundMessage,
    Message,
    MessageReceivedEvent,
    MessageRefusedEvent,
    MessageStatusEvent,
    WebhookEvent,
    WebhookTestData,
    WebhookTestEvent,
    Webhooks,
    WebhookVerificationError,
    verify_webhook,
)

__all__ = [
    "Airbox",
    "AsyncAirbox",
    "AirboxError",
    "Messages",
    "Templates",
    "Media",
    "Contacts",
    "Channels",
    "Test",
    "Webhooks",
    "verify_webhook",
    "WebhookVerificationError",
    "WebhookEvent",
    "MessageReceivedEvent",
    "MessageStatusEvent",
    "MessageRefusedEvent",
    "ChannelUpdatedEvent",
    "WebhookTestEvent",
    "InboundMessage",
    "Message",
    "Channel",
    "WebhookTestData",
]
__version__ = "0.5.0"
