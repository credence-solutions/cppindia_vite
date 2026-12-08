from fastapi import FastAPI

from src.common.errors import install_error_handlers
from src.common.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware


def create_app() -> FastAPI:
    app = FastAPI(title="CppIndia API", docs_url=None, redoc_url=None, openapi_url=None)
    install_error_handlers(app)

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
