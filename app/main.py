"""FastAPI application entry point."""

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.api.middleware import add_request_logging
from app.api.routes import router
from app.services.notifications import run_outbox_listener


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and stop the PostgreSQL outbox worker."""

    worker_task = asyncio.create_task(run_outbox_listener())

    yield

    worker_task.cancel()

    with suppress(asyncio.CancelledError):
        await worker_task


app = FastAPI(
    title="ClaimDesk API",
    version="1.0.0",
    lifespan=lifespan,
)

add_request_logging(app)

app.include_router(router)


@app.get("/health")
async def health():
    """Return a simple health-check response."""
    return {"status": "ok"}