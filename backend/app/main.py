from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from app.analysis.activity import AnalysisActivity
from app.api.router import register_api_routes
from app.config.settings import get_settings
from app.core.error_handlers import register_exception_handlers
from app.core.http_activity import HttpActivity
from app.core.incident_observations import IncidentObservations
from app.core.latency_activity import LatencyActivity
from app.core.product_activity import ProductActivity
from app.core.request_telemetry import RequestTelemetry, RequestTelemetryMiddleware
from app.logging.config import configure_logging


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger = structlog.get_logger(__name__)
    logger.info("application_started", environment=settings.environment)
    yield
    logger.info("application_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title=settings.app_name, lifespan=lifespan)
    activity = HttpActivity()
    product = ProductActivity(settings.api_v1_prefix)
    incidents = IncidentObservations()
    latency = LatencyActivity()
    application.state.http_activity = activity
    application.state.product_activity = product
    application.state.incident_observations = incidents
    application.state.latency_activity = latency
    application.state.analysis_activity = AnalysisActivity()

    def record_request(event: RequestTelemetry) -> None:
        incidents.record(event)
        latency.record(event)
        product.record(event)
        activity.record(event)

    application.add_middleware(RequestTelemetryMiddleware, sink=record_request)
    register_api_routes(application, v1_prefix=settings.api_v1_prefix)
    register_exception_handlers(application)
    return application


app = create_app()
