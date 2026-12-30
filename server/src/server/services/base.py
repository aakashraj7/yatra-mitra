import logging
from typing import Any

import httpx

log = logging.getLogger(__name__)
# httpx logs full request URLs at INFO level, and some of ours carry API keys.
logging.getLogger("httpx").setLevel(logging.WARNING)


class ServiceError(Exception):
    """An outside service could not answer."""


def fetch_json(
    http: httpx.Client, name: str, method: str, url: str, retries: int = 0, **kwargs: Any
) -> Any:
    """retries: extra tries after a timeout, a dropped connection or a server error."""
    for attempt in range(retries + 1):
        try:
            response = http.request(method, url, **{"timeout": 12, **kwargs})
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            # Only the error type: the message can contain the URL with an API key.
            log.warning("%s failed: %s", name, type(error).__name__)
            # A refused key or a used-up limit will not improve on a second try.
            temporary = isinstance(error, httpx.TransportError) or (
                isinstance(error, httpx.HTTPStatusError) and error.response.status_code >= 500
            )
            if not temporary or attempt == retries:
                raise ServiceError(f"{name} is unavailable") from None


def point_key(lat: float, lon: float) -> str:
    return f"{lat:.4f},{lon:.4f}"
