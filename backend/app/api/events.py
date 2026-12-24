"""Public events API so any website's backend can push payment events. (Phase 5.)"""
from fastapi import APIRouter

router = APIRouter(prefix="/events", tags=["events"])
