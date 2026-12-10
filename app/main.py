"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.middleware import add_request_logging
from app.api.routes import router

app = FastAPI(
    title="ClaimDesk API",
    version="1.0.0",
)

add_request_logging(app)

app.include_router(router)


@app.get("/health")
async def health():
    """Return a simple health-check response."""
    return {"status": "ok"}