import time
from fastapi import HTTPException

# Simple in-memory rate limiting (use Redis for production)
WINDOW = 60  # seconds
MAX_CALLS = 30
_calls = {}


def check_rate(token: str):
    """Check if the token has exceeded the rate limit."""
    now = time.time()
    rec = _calls.get(token)

    if not rec:
        _calls[token] = {"ts": now, "count": 1}
        return

    # If window passed, reset
    if now - rec["ts"] > WINDOW:
        _calls[token] = {"ts": now, "count": 1}
        return

    if rec["count"] >= MAX_CALLS:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Max {MAX_CALLS} requests per {WINDOW} seconds."
        )

    rec["count"] += 1


def cleanup_old_entries():
    """Periodic cleanup of old rate limit entries."""
    now = time.time()
    to_delete = []

    for token, rec in _calls.items():
        if now - rec["ts"] > WINDOW * 2:
            to_delete.append(token)

    for token in to_delete:
        del _calls[token]
