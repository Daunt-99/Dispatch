"""Bounded, per-process rate limits and optional header authentication."""

import os
from collections import OrderedDict, deque
from hmac import compare_digest
from math import ceil
from time import monotonic

from fastapi import Request
from fastapi.responses import JSONResponse


class RateLimiter:
    def __init__(self, max_clients: int = 4096):
        self.clients: OrderedDict = OrderedDict()
        self.max_clients = max_clients

    def check(self, key: tuple[str, str], limit: int, now: float) -> int:
        if limit == 0:
            return 0
        events = self.clients.setdefault(key, deque())
        while events and events[0] <= now - 60:
            events.popleft()
        self.clients.move_to_end(key)
        while len(self.clients) > self.max_clients:
            self.clients.popitem(last=False)
        if len(events) >= limit:
            return max(1, ceil(60 - (now - events[0])))
        events.append(now)
        return 0


limiter = RateLimiter()


async def protect_api(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        host = request.client.host if request.client else "unknown"
        # Forwarded headers are deliberately ignored; trust proxies via Uvicorn configuration.
        try:
            limit = max(0, int(os.getenv("DISPATCH_RATE_LIMIT", "60")))
            optimize_limit = max(0, int(os.getenv("DISPATCH_OPTIMIZE_LIMIT", "10")))
        except ValueError:
            return JSONResponse(
                {"detail": "The backend rate-limit configuration is invalid."}, status_code=503
            )
        retry = limiter.check((host, "api"), limit, monotonic())
        if request.url.path == "/api/optimize" and not retry:
            retry = limiter.check(
                (host, "optimize"),
                optimize_limit,
                monotonic(),
            )
        if retry:
            return JSONResponse(
                {"detail": "Too many requests. Wait and try again."},
                status_code=429,
                headers={"Retry-After": str(retry)},
            )
        expected = os.getenv("DISPATCH_API_KEY", "")
        provided = request.headers.get("X-API-Key", "")
        if expected and not compare_digest(expected.encode(), provided.encode()):
            return JSONResponse(
                {"detail": "A valid API key is required. Enter it in API access settings."},
                status_code=401,
            )
        try:
            length = int(request.headers.get("content-length", "0"))
            if length < 0:
                raise ValueError
        except ValueError:
            return JSONResponse({"detail": "Invalid Content-Length header."}, status_code=400)
        if length > 200_000:
            return JSONResponse(
                {"detail": "Request body exceeds the 200 KB limit."}, status_code=413
            )
        chunks = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > 200_000:
                return JSONResponse(
                    {"detail": "Request body exceeds the 200 KB limit."}, status_code=413
                )
            chunks.append(chunk)
        request._body = b"".join(chunks)
    return await call_next(request)
