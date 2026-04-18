import logging
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings

logger = logging.getLogger("app.requests")


class LoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())
        start_time = time.perf_counter()
        request.state.request_id = request_id
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response


@dataclass
class RateBucket:
    requests: deque[float]


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.settings = get_settings()
        self.store: dict[str, RateBucket] = defaultdict(lambda: RateBucket(deque()))

    async def dispatch(self, request: Request, call_next):
        try:
            self._check_limit(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        return await call_next(request)

    def _check_limit(self, request: Request) -> None:
        identifier = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = self.store[identifier]
        while bucket.requests and now - bucket.requests[0] > self.settings.rate_limit_window_seconds:
            bucket.requests.popleft()
        if len(bucket.requests) >= self.settings.rate_limit_capacity:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded",
            )
        bucket.requests.append(now)
