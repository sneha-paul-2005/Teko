from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import auth, dashboard, events, health, unsubscribe, webhooks
from app.core.config import settings
from app.workers.scheduler import start_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = start_scheduler() if settings.scheduler_enabled else None
    yield
    if scheduler:
        scheduler.shutdown()


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(webhooks.router)
app.include_router(events.router)
app.include_router(unsubscribe.router)
