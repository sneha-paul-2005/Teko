"""Razorpay webhook endpoint. (Phase 1, Day 2: signature verification and case creation.)"""
from fastapi import APIRouter

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
