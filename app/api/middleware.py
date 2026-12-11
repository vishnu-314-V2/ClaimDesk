"""HTTP request logging middleware."""

import logging
import time

from fastapi import FastAPI, Request

logger = logging.getLogger("claimdesk.requests")


def add_request_logging(app: FastAPI):
    """Log HTTP method, path, status code and request duration."""

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start_time = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            duration = time.perf_counter() - start_time

            logger.exception(
                "%s %s failed after %.3f seconds",
                request.method,
                request.url.path,
                duration,
            )
            raise

        duration = time.perf_counter() - start_time

        logger.info(
            "%s %s -> %s (%.3f seconds)",
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )

        return response
