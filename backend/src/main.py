import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.announcements.router import router as announcements_router
from src.announcements.service import resume_announcements
from src.maintenance.scheduler import start_scheduler, stop_scheduler
from src.settings import get_settings

from src.audit.router import router as audit_router
from src.auth.router import router as auth_router
from src.auth.staff_router import router as staff_router
from src.cfp import service as _cfp_service  # noqa: F401  (registers verifiers)
from src.cfp.router_public import router as cfp_public_router
from src.cfp.router_admin import router as cfp_admin_router
from src.events.router_admin import router as events_admin_router
from src.registrations import service as _registration_service  # noqa: F401  (registers verifiers)
from src.registrations.router_public import router as registration_public_router
from src.common.errors import install_error_handlers
from src.common.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from src.email.router_admin import router as email_admin_router
from src.email.router_public import router as email_public_router
from src.public.verify import router as verify_router


logger = logging.getLogger(__name__)


async def _resume_in_background() -> None:
    try:
        await resume_announcements()
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("could not resume announcements")


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = None
    resume = None
    if get_settings().environment != "test":
        # A long resume (many recipients) must not hold up startup.
        resume = asyncio.create_task(_resume_in_background(), name="resume-announcements")
        task = start_scheduler()
    try:
        yield
    finally:
        if resume is not None:
            resume.cancel()
            try:
                await resume
            except asyncio.CancelledError:
                pass
        if task is not None:
            await stop_scheduler(task)


def create_app() -> FastAPI:
    app = FastAPI(
        title="CppIndia API", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    install_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(staff_router)
    app.include_router(audit_router)
    app.include_router(email_admin_router)
    app.include_router(email_public_router)
    app.include_router(cfp_public_router)
    app.include_router(cfp_admin_router)
    app.include_router(registration_public_router)
    app.include_router(events_admin_router)
    app.include_router(announcements_router)
    app.include_router(verify_router)

    @app.get("/api/v1/health")
    async def health():
        return {"status": "ok"}

    app.add_middleware(BodySizeLimitMiddleware)

    # Security headers must sit outside Starlette's ServerErrorMiddleware (which
    # serves the 500 handler), so wrap the fully built stack rather than add_middleware.
    build = app.build_middleware_stack
    app.build_middleware_stack = lambda: SecurityHeadersMiddleware(build())
    return app


app = create_app()
