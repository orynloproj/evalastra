from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor

from app.api.v1 import catalog, execution, identity
from app.core.config import get_settings
from app.core.errors import AppError, error_body

settings = get_settings()
app = FastAPI(title="Evalastra", version="0.1.0", description="Multi-tenant AI agent evaluation platform")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LimitBodySize:
    def __init__(self, app, max_bytes: int) -> None:  # noqa: ANN001
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] == "http":
            for key, value in scope.get("headers", []):
                if key.lower() == b"content-length" and int(value) > self.max_bytes:
                    response = JSONResponse(
                        status_code=413,
                        content=error_body("payload_too_large", "Request body is too large"),
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


app.add_middleware(LimitBodySize, max_bytes=settings.max_request_bytes)


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=error_body(exc.code, exc.message, exc.details))


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=error_body("validation_error", "Request validation failed", {"errors": exc.errors()}),
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "time": datetime.now(UTC).isoformat()}


app.include_router(identity.router, prefix="/api/v1")
app.include_router(catalog.router, prefix="/api/v1")
app.include_router(execution.router, prefix="/api/v1")

provider = TracerProvider()
if settings.otel_console:
    provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
trace.set_tracer_provider(provider)
FastAPIInstrumentor.instrument_app(app)
