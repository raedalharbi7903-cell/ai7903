from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.v1.account import router as account_router
from app.api.v1.analysis import router as analysis_router
from app.api.v1.billing import router as billing_router
from app.api.v1.engineering import router as engineering_router
from app.api.v1.history import router as history_router
from app.api.v1.intelligence_health import router as intelligence_health_router
from app.api.v1.support import founder_router as founder_support_router
from app.api.v1.support import router as support_router
from app.api.v1.watchlist import router as watchlist_router

v1_router = APIRouter()
v1_router.include_router(health_router)
v1_router.include_router(account_router)
v1_router.include_router(analysis_router)
v1_router.include_router(history_router)
v1_router.include_router(watchlist_router)
v1_router.include_router(billing_router)
v1_router.include_router(support_router)
v1_router.include_router(founder_support_router)
v1_router.include_router(engineering_router)
v1_router.include_router(intelligence_health_router)
