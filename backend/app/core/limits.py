"""Basic protection for every request: rate limits, size limit and safe browser headers.
Counts are kept in memory, which is enough for a single server."""
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

MAX_BODY = 256 * 1024
LIMITS = {"/auth/login": 10, "/auth/signup": 5, "/v1/events": 120}  # per minute, per address
HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"}
hits: dict = defaultdict(deque)


def too_many(address: str, path: str) -> bool:
    limit = LIMITS.get(path.rstrip("/"))
    if not limit:
        return False
    now = time.monotonic()
    seen = hits[(address, path.rstrip("/"))]
    while seen and now - seen[0] > 60:
        seen.popleft()
    if len(seen) >= limit:
        return True
    seen.append(now)
    return False


async def protect(request: Request, call_next):
    size = request.headers.get("content-length", "0")
    if not size.isdigit() or int(size) > MAX_BODY:
        return JSONResponse({"detail": "Request is too large"}, 413)
    if request.method == "POST" and too_many(request.client.host if request.client else "?", request.url.path):
        return JSONResponse({"detail": "Too many attempts. Wait a minute and try again."}, 429)
    response = await call_next(request)
    response.headers.update(HEADERS)
    return response
