from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, TypedDict

from ._webhooks import Channel

ConnectLinkLanguage = Literal["ru", "en"]
ConnectLinkCategory = Literal[
    "APPAREL",
    "AUTO",
    "BEAUTY",
    "EDU",
    "ENTERTAIN",
    "EVENT_PLAN",
    "FINANCE",
    "GOVT",
    "GROCERY",
    "HEALTH",
    "HOTEL",
    "NONPROFIT",
    "OTHER",
    "PROF_SERVICES",
    "RESTAURANT",
    "RETAIL",
    "TRAVEL",
]
ConnectLinkCountry = Literal[
    "KZ", "RU", "UZ", "KG", "TJ", "TM", "AZ", "AM", "GE", "BY", "UA", "MD", "TR", "AE", "DE", "GB", "US", "auto"
]


class ConnectLinkPhone(TypedDict, total=False):
    """The new number's profile in Meta's signup. Meta takes all three together, so send all three or none."""

    display_name: Optional[str]
    """The number's name in WhatsApp, up to 75 characters."""
    category: ConnectLinkCategory
    """The business category. Needed with ``display_name``."""
    description: Optional[str]
    """What the business does, up to 512 characters. Needed with ``display_name``."""


class ConnectLinkBusiness(TypedDict, total=False):
    """The client's business portfolio at Meta, or the details to make one."""

    id: str
    """The id of an existing portfolio, 6 to 20 digits. With it, the other fields are left out."""
    name: Optional[str]
    """The name of the portfolio made for a new client, up to 75 characters. Needed with ``email`` and ``website``."""
    email: Optional[str]
    website: Optional[str]
    """An ``http`` or ``https`` link of up to 256 characters."""
    country: ConnectLinkCountry
    """A listed code, or ``auto`` to take it from ``phone``. ``KZ`` when neither is given."""
    phone: Optional[str]
    """In E.164, up to 32 characters."""


class ConnectLink(TypedDict):
    """A connect link: the page where a client connects WhatsApp and Instagram."""

    url: str
    """The address to send the client. It works until ``expires_at``."""
    expires_at: str
    """When the link stops working, 7 days after it was made."""
    connected_channels: List[Literal["whatsapp", "instagram"]]
    """The channels the client connected through the link. Empty until one connects."""
    created_at: str


class _GoLiveStepRequired(TypedDict):
    step: Literal["claim", "webhook", "live_key", "channel", "first_message", "payment"]
    by: Literal["agent", "person"]
    done: bool
    title: str
    description: str


class GoLiveStep(_GoLiveStepRequired, total=False):
    """One step to going live. ``by`` says who takes it: ``agent`` at ``endpoint``, ``person`` at ``url``."""

    page: str
    url: Optional[str]
    endpoint: Optional[str]


class CurrentWorkspace(TypedDict):
    """The workspace a key works in and what is left before it goes live: the answer of ``workspace.get()``."""

    workspace: Dict[str, str]
    """The workspace's ``id`` and ``name``."""
    claim_by: Optional[str]
    """When the workspace goes unless a person claims it. ``None`` once claimed and for any other workspace."""
    live: bool
    to_go_live: List[GoLiveStep]


class WorkspaceState(TypedDict):
    """A workspace of the account with what is left before it goes live."""

    id: str
    name: str
    live: bool
    to_go_live: List[GoLiveStep]


class WorkspaceDetail(WorkspaceState):
    """One workspace with its channels, as ``GET /v1/channels`` lists them for a live key."""

    channels: List[Channel]


class NewWorkspaceKey(TypedDict):
    """A key of a new workspace."""

    id: str
    name: str
    mode: Literal["live", "test"]
    key: str
    """The key itself, shown this once."""
    created_at: str


class WorkspaceKeys(TypedDict):
    live: NewWorkspaceKey
    test: NewWorkspaceKey


class CreatedWorkspace(WorkspaceState, total=False):
    """A workspace just made. ``keys`` holds its live and test keys, shown this once.

    ``keys`` is absent, or ``None``, when an ``idempotency_key`` replays the call, so keep the keys from the first answer.
    """

    keys: Optional[WorkspaceKeys]


class AccountWebhook(TypedDict):
    url: Optional[str]
    events: List[str]


class AccountBalance(TypedDict):
    amount: int
    """In the currency's minor units."""
    currency: str
    """Such as ``"KZT"``."""


class _AccountRequired(TypedDict):
    id: str
    name: str
    created_at: str
    workspaces: int
    """How many workspaces the account runs on the API plan."""
    webhook: AccountWebhook
    """The one webhook address the account's workspaces share. ``url`` is ``None`` until one is set."""


class Account(_AccountRequired, total=False):
    """The account an account key belongs to."""

    balance: Optional[AccountBalance]
    """The account's balance, only while the wallet is on. Absent, or ``None``, otherwise."""


__all__ = [
    "Account",
    "AccountBalance",
    "AccountWebhook",
    "ConnectLink",
    "ConnectLinkBusiness",
    "ConnectLinkCategory",
    "ConnectLinkCountry",
    "ConnectLinkLanguage",
    "ConnectLinkPhone",
    "CreatedWorkspace",
    "CurrentWorkspace",
    "GoLiveStep",
    "NewWorkspaceKey",
    "WorkspaceDetail",
    "WorkspaceKeys",
    "WorkspaceState",
]
