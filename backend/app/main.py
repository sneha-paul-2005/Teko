from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from app.api import auth, dashboard, events, health, settings as merchant_settings, unsubscribe, webhooks
from app.core.config import settings
from app.core.limits import protect
from app.workers.scheduler import start_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Never start a real server with a guessable secret
    if settings.environment != "development" and len(settings.secret_key) < 32:
        raise RuntimeError("Set SECRET_KEY to at least 32 random characters")
    scheduler = start_scheduler() if settings.scheduler_enabled else None
    yield
    if scheduler:
        scheduler.shutdown()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.middleware("http")(protect)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(merchant_settings.router)
app.include_router(webhooks.router)
app.include_router(events.router)
app.include_router(unsubscribe.router)


@app.get("/", include_in_schema=False)
def website():
    return FileResponse(Path(__file__).parent / "static" / "index.html")
