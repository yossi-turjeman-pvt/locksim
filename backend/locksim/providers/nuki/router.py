"""
Nuki Web API simulator — main router.
Mounts all Nuki-compatible endpoints under /nuki prefix.
"""
from fastapi import APIRouter
from locksim.providers.nuki.smartlock_router import router as smartlock_router
from locksim.providers.nuki.auth_router import router as auth_router
from locksim.providers.nuki.webhook_router import router as webhook_router

router = APIRouter()
router.include_router(auth_router, tags=["Nuki OAuth"])
router.include_router(smartlock_router, tags=["Nuki SmartLock"])
router.include_router(webhook_router, tags=["Nuki Webhook"])
