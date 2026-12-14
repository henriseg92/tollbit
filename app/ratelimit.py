"""Tiny in-memory rate limiter (per process) for login / signup endpoints.

Not a replacement for a WAF, but enough to stop password brute force and
scripted mass sign-ups farming the signup bonus. Disable with
TOLLBIT_RATE_LIMIT=0 (the test suite does this).
"""
import os
import threading
import time
from collections import defaultdict, deque

ENABLED = os.environ.get("TOLLBIT_RATE_LIMIT", "1").strip().lower() not in ("0", "false", "no")

_hits = defaultdict(deque)
_lock = threading.Lock()


def client_ip(request):
    # uvicorn runs with --proxy-headers, so request.client is the real client
    return request.client.host if request.client else "unknown"


def allow(bucket, key, limit, window_seconds):
    """Record one hit for (bucket, key); False when over `limit` per window."""
    if not ENABLED:
        return True
    now = time.monotonic()
    with _lock:
        q = _hits[(bucket, key)]
        while q and now - q[0] > window_seconds:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(_hits) > 50_000:  # keep memory bounded
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > 3600]:
                del _hits[k]
        return True
