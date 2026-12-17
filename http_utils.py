"""Shared HTTP helper: GET with retry and exponential backoff for transient failures."""

import time

import requests

from config import REQUEST_TIMEOUT

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 1.5


def get_with_retry(url: str, headers: dict | None = None, timeout: int = REQUEST_TIMEOUT,
                   max_attempts: int = MAX_ATTEMPTS, sleep=time.sleep) -> requests.Response:
    """GET a URL, retrying on connection errors, timeouts, and 429/5xx responses.

    Non-retryable HTTP errors (e.g. 403, 404) raise immediately. After the
    final attempt the last requests exception is raised, so callers can keep
    wrapping this in their own `except requests.RequestException`.
    """
    last_exc: requests.RequestException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = requests.get(url, headers=headers, timeout=timeout)
            if response.status_code in RETRY_STATUS and attempt < max_attempts:
                last_exc = requests.HTTPError(f"HTTP {response.status_code}", response=response)
            else:
                response.raise_for_status()
                return response
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_exc = exc
            if attempt == max_attempts:
                raise
        sleep(BACKOFF_BASE_SECONDS ** attempt)
    raise last_exc  # pragma: no cover - loop always returns or raises
