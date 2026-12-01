"""Python SDK for the Airbox API: WhatsApp and Instagram messages through one REST API."""

from ._client import Airbox, AirboxError, AsyncAirbox

__all__ = ["Airbox", "AsyncAirbox", "AirboxError"]
__version__ = "0.1.0"
