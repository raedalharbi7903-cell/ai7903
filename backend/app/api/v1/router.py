from fastapi import APIRouter

from app.api.health import router as health_router
from app.api.v1.account import router as account_router
from app.api.v1.analysis import router as analysis_router
from app.api.v1.billing import router as billing_router
from app.api.v1.board import router as board_router
from app.api.v1.command_center import router as command_center_router
from app.api.v1.engineering import router as engineering_router
from app.api.v1.evolution import router as evolution_router
from app.api.v1.executive_overview import router as executive_overview_router
from app.api.v1.financial_center import router as financial_center_router
from app.api.v1.governance import router as governance_router
from app.api.v1.governance_action import router as governance_action_router
from app.api.v1.history import router as history_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.intelligence_health import router as intelligence_health_router
from app.api.v1.latency import router as latency_router
from app.api.v1.product_activity import router as product_activity_router
from app.api.v1.recovery import router as recovery_router
from app.api.v1.research_replay import router as research_replay_router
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
v1_router.include_router(product_activity_router)
v1_router.include_router(incidents_router)
v1_router.include_router(recovery_router)
v1_router.include_router(command_center_router)
v1_router.include_router(latency_router)
v1_router.include_router(governance_router)
v1_router.include_router(research_replay_router)
v1_router.include_router(executive_overview_router)
v1_router.include_router(board_router)
v1_router.include_router(evolution_router)
v1_router.include_router(financial_center_router)
v1_router.include_router(governance_action_router)
