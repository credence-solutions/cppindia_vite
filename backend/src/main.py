from fastapi import FastAPI

from src.common.errors import install_error_handlers
from src.common.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware


def create_app() -> FastAPI:
    app = FastAPI(title="CppIndia API", docs_url=None, redoc_url=None, openapi_url=None)
    install_error_handlers(app)

    @app.get("/api/v1/health")
    async def health():
        return {"status": "ok"}

    # Outermost last: security headers wrap everything, including 413 responses.
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    return app


app = create_app()
