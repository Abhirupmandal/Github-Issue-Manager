"""Shared helpers for GitHub REST API calls.

Every call in the app should go through these helpers, so timeouts, retry
and backoff are applied in one place.
"""
import time

import requests


DEFAULT_TIMEOUT = 15
MAX_RETRIES = 3
RETRY_STATUSES = {429, 500, 502, 503, 504}


def github_request(method, url, headers=None, timeout=DEFAULT_TIMEOUT, **kwargs):
    """Run one GitHub request with a timeout and retry on 429/5xx."""
    headers = dict(headers or {})
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = requests.request(method, url, headers=headers, timeout=timeout, **kwargs)
        except requests.RequestException:
            if attempt == MAX_RETRIES:
                raise
            time.sleep(min(2 ** attempt, 8))
            continue

        if response.status_code in RETRY_STATUSES and attempt < MAX_RETRIES:
            delay = _retry_delay(response, attempt)
            time.sleep(delay)
            continue
        return response
    return response


def _retry_delay(response, attempt):
    retry_after = response.headers.get('Retry-After')
    if retry_after and retry_after.isdigit():
        return min(int(retry_after), 30)
    return min(2 ** attempt, 8)


def fetch_pages(url, headers, params=None, max_pages=5, timeout=DEFAULT_TIMEOUT):
    """Fetch up to max_pages of a paginated list endpoint.

    Returns a list of items. Stops early when a page is short.
    """
    items = []
    params = dict(params or {})
    for page in range(1, max_pages + 1):
        params['page'] = page
        params.setdefault('per_page', 100)
        response = github_request('GET', url, headers=headers, params=params, timeout=timeout)
        if response.status_code != 200:
            return None, response
        batch = response.json()
        if not isinstance(batch, list) or not batch:
            break
        items.extend(batch)
        if len(batch) < params['per_page']:
            break
    return items, None
