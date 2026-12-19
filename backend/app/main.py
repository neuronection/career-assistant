import asyncio
import contextlib
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router
from app.api.v1.deprecations import (
    DEPRECATION_HEADER,
    SUCCESSOR_LINK_CANONICAL,
    SUNSET_HEADER,
    response_link_header,
)
from app.auth.install import install_identity
from app.core.boot import configure_logging, validate_boot_config
from app.core.config import Settings, settings
from app.core.errors import (
    AccountLockedError,
    AIBudgetExceededError,
    AINotConfiguredError,
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
)
from app.middleware import (
    PersonaBodyLimitMiddleware,
    ProfileBindingMiddleware,
    SpaStaticFiles,
    mount_rate_limiting,
    mount_security_headers,
)
from app.services.profile.document_storage import DocumentStorage
from app.storage.bootstrap import open_configured_store, register, resolve_storage_config
from app.storage.health import STATUS_DEGRADED, STATUS_UNAVAILABLE, StorageHealthProbe
from app.storage.object_storage import (
    InvalidObjectKey,
    ObjectNotFound,
    ObjectTooLarge,
    StorageAuthError,
    StorageConfigError,
    StorageError,
    StorageUnavailable,
    UnsupportedOperation,
)

logger = logging.getLogger(__name__)


def _find_spa_dist() -> Path | None:
    """Locate the built SPA directory, or None to serve the API only.

    Resolution order: explicit SPA_DIST setting, frozen-bundle path
    (PyInstaller, Phase 11), then the repository checkout layout.
    """
    candidates = []
    if settings.spa_dist:
        candidates.append(Path(settings.spa_dist))
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidates.append(Path(bundled) / "frontend" / "dist")
    here = Path(__file__).resolve()
    candidates.append(here.parents[2] / "frontend" / "dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


class _McpSlashMiddleware:
    """Serve the MCP mount roots without Starlette trailing-slash redirects.

    Runs after the auth-kit route classifier (which normalizes one trailing
    slash) and before routing, so the mounted FastMCP ASGI app receives its
    root path without a 307.
    """

    _ROOTS = ("/mcp", "/api/v1/mcp-server")

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if path in self._ROOTS:
                scope = {**scope, "path": path + "/", "raw_path": (path + "/").encode()}
        await self.app(scope, receive, send)


class _McpAliasHeadersMiddleware:
    """Product-local /mcp alias headers + telemetry (canonical stays clean)."""

    def __init__(self, app, *, logger: logging.Logger) -> None:
        self.app = app
        self.logger = logger

    @staticmethod
    def _is_alias(path: str) -> bool:
        return path == "/mcp" or path.startswith("/mcp/")

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not self._is_alias(scope.get("path", "")):
            await self.app(scope, receive, send)
            return
        self.logger.info(
            "alias_route_hit product=career alias=/mcp canonical=%s method=%s",
            SUCCESSOR_LINK_CANONICAL,
            scope.get("method", "GET"),
        )

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                from starlette.datastructures import MutableHeaders

                headers = MutableHeaders(scope=message)
                headers["Deprecation"] = DEPRECATION_HEADER
                headers["Sunset"] = SUNSET_HEADER
                headers["Link"] = response_link_header(SUCCESSOR_LINK_CANONICAL)
            await send(message)

        await self.app(scope, receive, send_with_headers)


class _McpNoStoreMiddleware:
    """No-store headers on token/code-bearing MCP management responses.

    Covers successful responses and error rejections (validation, auth,
    rate-limit) for the connected-clients, admin MCP and compatibility token APIs.
    """

    _PREFIXES = (
        "/api/v1/me/mcp-clients",
        "/api/v1/admin/mcp-server",
        "/api/v1/admin/tools/connectors",
        "/api/v1/ai/mcp",
    )

    def __init__(self, app) -> None:
        self.app = app

    @classmethod
    def _matches(cls, path: str) -> bool:
        return any(path == prefix or path.startswith(prefix + "/") for prefix in cls._PREFIXES)

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not self._matches(str(scope.get("path") or "")):
            await self.app(scope, receive, send)
            return

        async def send_no_store(message):
            if message["type"] == "http.response.start":
                from starlette.datastructures import MutableHeaders

                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["Pragma"] = "no-cache"
                headers["Expires"] = "0"
            await send(message)

        await self.app(scope, receive, send_no_store)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Configure logging, then serve (boot guards run in create_app)."""
    configure_logging()
    # GitOps desired-state reconcile at boot (plan 32 Phase 3 / ADR-0040
    # D13) — best-effort, never fatal: reconcile installs and moves pins
    # only; a failed fetch leaves pins untouched.
    from app.extensions.lifecycle import reconcile_boot
    from app.services.job_worker import drain_queue, start_workers

    # Warm VAPID keys before any dispatch can run: generating them lazily
    # inside a notification emit would write on a second connection while
    # the caller's transaction holds the SQLite write lock.
    from app.services.notification_channels import get_channel
    from app.services.scheduler.runner import start_scheduler

    try:
        await reconcile_boot()
    except Exception:
        logger.warning("extension desired-state reconcile failed at boot", exc_info=True)

    channel = get_channel("browser")
    if channel is not None and channel.available():
        from app.services.webpush_service import get_or_create_vapid_keys

        try:
            await get_or_create_vapid_keys()
        except Exception:
            logger.warning("VAPID key warm-up failed; browser push degraded", exc_info=True)

    # Warm the LangGraph checkpointer BEFORE any worker or request can run:
    # its first-run migration issues CREATE INDEX CONCURRENTLY, which waits
    # on every pre-existing transaction snapshot — running it lazily
    # mid-flight (a handler's own open session included) self-deadlocks.
    from app.ai.checkpointer import get_checkpointer, prune_desktop_checkpoints

    try:
        await get_checkpointer()
    except Exception:
        logger.warning("Checkpointer warm-up failed; graph flows degraded", exc_info=True)
    # Retention beat (plan 98): desktop checkpoints grow unboundedly —
    # prune stale threads at boot (server-mode Postgres: Phase-4 trigger).
    pruned = prune_desktop_checkpoints()
    if pruned:
        logger.info("Checkpoint prune removed %d stale rows", pruned)

    workers = await start_workers(
        settings.jobs_workers,
        ingest_worker_count=settings.jobs_ingest_workers,
        vector_worker_count=settings.jobs_vector_workers,
    )
    scheduler_task = await start_scheduler()
    # Boot complete (readiness hard check, plan 64 §1.4): schedulers and
    # workers are running. `/ready` flips from 503 to 200 only after this.
    app.state.boot_complete = True
    try:
        yield
    finally:
        # Quit order: stop scheduling first, then drain the queue
        # (bounded — force-kill recovery requeues strays per), then
        # stop the workers.
        if scheduler_task is not None:
            scheduler_task.cancel()
            await asyncio.gather(scheduler_task, return_exceptions=True)
        try:
            await asyncio.wait_for(drain_queue(), timeout=max(settings.jobs_drain_seconds, 1))
        except (TimeoutError, Exception):
            logger.warning("Queue drain incomplete at shutdown", exc_info=True)
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
        try:
            from app.services.cv.cv_pdf_service import shutdown_engine

            await shutdown_engine()
        except Exception:
            logger.warning("PDF engine shutdown failed", exc_info=True)
        try:
            from app.extensions.runtime.http import close_connector_client

            await close_connector_client()
        except Exception:
            logger.warning("Connector client shutdown failed", exc_info=True)
        try:
            from app.ai.tracing import sink as tracing_sink

            tracing_sink().shutdown()
        except Exception:
            logger.warning("Tracing shutdown failed", exc_info=True)
        try:
            app.state.objects.close()
        except Exception:
            logger.warning("Object-storage shutdown failed", exc_info=True)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application (API + optional SPA mount).

    The build and the services read the module-global `settings`; the
    optional argument swaps that instance in for the whole build (the
    family DI seam, plan 20 D5). Entrypoints reuse the module-level `app`
    so each process constructs the application exactly once.
    """
    if settings is not None:
        globals()["settings"] = settings
    settings = globals()["settings"]
    # Resolve (and fail) the storage configuration before anything serves:
    # a bad bucket/container, credential pair, TLS or cloud/local mismatch
    # is a boot error, never a first-upload error (ADR-0057).
    resolve_storage_config(settings)
    application = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.state.settings = settings
    storage_config, objects = open_configured_store(settings)
    register(storage_config, objects)
    application.state.storage_config = storage_config
    application.state.objects = objects
    application.state.storage_health = StorageHealthProbe(storage_config, objects)
    application.state.document_storage = DocumentStorage(objects)
    # Readiness gate (plan 64 §1.4): flipped True by the lifespan once
    # boot completed (workers + scheduler live). Until then `/ready`
    # answers 503 so a proxy never routes traffic into a half-booted app.
    application.state.boot_complete = False
    # Kit limiter (plan 21); security headers mount after the auth kit so
    # they also wrap the kit's direct JSON refusals.
    mount_rate_limiting(application)
    application.add_middleware(PersonaBodyLimitMiddleware)

    # §15 binding runs INSIDE session enforcement: the auth kit mounts
    # after this line, so its middleware wraps the binding one and the
    # verified `nx_principal` is in scope state when we read it (study's
    # ordering). The MCP slash normalizer sits after RouteClass (which
    # strips trailing slashes) and before routing.
    application.add_middleware(ProfileBindingMiddleware)
    application.add_middleware(_McpSlashMiddleware)

    # Production boot guards (ADR-0028): fail fast BEFORE the keyring is
    # built, so weak/partial pins die with BootConfigError's guidance
    # instead of a raw KeyRing ValueError at construction.
    try:
        for warning in validate_boot_config():
            logger.warning("Boot config warning: %s", warning)
    except Exception as exc:
        logger.critical("Refusing to boot: %s", exc)
        raise

    install_identity(application, settings, spa_build=_find_spa_dist() is not None)
    # Outer to the auth-kit middleware (RouteClass/ShellGate/CSRF/SessionAuth)
    # so direct refusal responses carry the baseline headers; VersionPreview
    # stays outermost to override the preview CSP.
    mount_security_headers(application)

    @application.exception_handler(AccountLockedError)
    async def account_locked_handler(request: Request, exc: AccountLockedError):
        """Brute-force lockout → 423 with generic-ish guidance."""
        return JSONResponse(status_code=423, content={"detail": str(exc)})

    @application.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError):
        """Domain errors → 400 with message."""
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    from app.services.personas import PersonaApiError

    @application.exception_handler(PersonaApiError)
    async def persona_api_error_handler(request: Request, exc: PersonaApiError):
        """Persona validation/authz failures carry a typed status and code."""
        return JSONResponse(status_code=exc.status, content={"detail": exc.detail})

    @application.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError):
        """Missing entities → 404."""
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @application.exception_handler(PermissionDeniedError)
    async def permission_denied_handler(request: Request, exc: PermissionDeniedError):
        """Ownership violations → 403."""
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @application.exception_handler(ConflictError)
    async def conflict_error_handler(request: Request, exc: ConflictError):
        """Concurrent modification → 409."""
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    from app.services.retrieval_actions import RetrievalActionRefused

    @application.exception_handler(RetrievalActionRefused)
    async def retrieval_refusal_handler(request: Request, exc: RetrievalActionRefused):
        """A retrieval gate/state refusal carries its structured evidence."""
        return JSONResponse(status_code=409, content=exc.payload)

    @application.exception_handler(AIBudgetExceededError)
    async def ai_budget_handler(request: Request, exc: AIBudgetExceededError):
        """An exhausted AI token budget → 429, like the rate limiter."""
        return JSONResponse(status_code=429, content={"detail": str(exc)})

    @application.exception_handler(AINotConfiguredError)
    async def ai_not_configured_handler(request: Request, exc: AINotConfiguredError):
        """Mock/unconfigured AI in production → 503 (never serve fake results)."""
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    # Object-storage failures map onto the HTTP edge with contract classes
    # (ADR-0057 §6): a missing object is a 404, an oversized body a 413, a
    # backend that cannot perform the operation a 409, transient/provider
    # auth failures a 503, and configuration/programmer errors a 500.
    @application.exception_handler(ObjectTooLarge)
    async def object_too_large_handler(request: Request, exc: ObjectTooLarge):
        return JSONResponse(status_code=413, content={"detail": str(exc)})

    @application.exception_handler(ObjectNotFound)
    async def object_not_found_handler(request: Request, exc: ObjectNotFound):
        return JSONResponse(status_code=404, content={"detail": "Object not found"})

    @application.exception_handler(UnsupportedOperation)
    async def unsupported_operation_handler(request: Request, exc: UnsupportedOperation):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @application.exception_handler(StorageUnavailable)
    async def storage_unavailable_handler(request: Request, exc: StorageUnavailable):
        logger.warning("Object storage unavailable: %s", type(exc).__name__)
        return JSONResponse(
            status_code=503, content={"detail": "Object storage is temporarily unavailable"}
        )

    @application.exception_handler(StorageAuthError)
    async def storage_auth_handler(request: Request, exc: StorageAuthError):
        logger.error("Object storage auth failure: %s", type(exc).__name__)
        return JSONResponse(
            status_code=503, content={"detail": "Object storage credentials are unavailable"}
        )

    @application.exception_handler(StorageConfigError)
    async def storage_config_handler(request: Request, exc: StorageConfigError):
        logger.error("Object storage config failure: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Object storage is misconfigured"})

    @application.exception_handler(InvalidObjectKey)
    async def invalid_object_key_handler(request: Request, exc: InvalidObjectKey):
        logger.error("Object storage key failure: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Invalid object key"})

    @application.exception_handler(StorageError)
    async def storage_error_handler(request: Request, exc: StorageError):
        logger.warning("Object storage operation failed: %s", type(exc).__name__)
        return JSONResponse(
            status_code=503, content={"detail": "Object storage is temporarily unavailable"}
        )

    from fastapi.exceptions import RequestValidationError

    @application.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, exc: RequestValidationError):
        """422 with the field errors; the echoed input is dropped.

        The default handler serializes the offending input, which breaks the
        response for a non-JSON-compliant value (``Infinity``) and reflects
        user data back; keep the location, message and type only.
        """
        detail = [
            {key: value for key, value in error.items() if key in {"loc", "msg", "type"}}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    application.include_router(api_router)

    # MCP server: one FastMCP app/verifier/lifespan/rate-limiter at the
    # canonical mount and the local-only /mcp alias. The inner app serves
    # at its root (the mount strips the prefix), and its lifespan owns the
    # session manager's task group, composed into the app lifespan below.
    from app.ai.mcp_server import build_mcp_asgi_app

    mcp_asgi = build_mcp_asgi_app()
    application.state.mcp_asgi = mcp_asgi
    application.mount("/api/v1/mcp-server", mcp_asgi, name="mcp_server")
    application.mount("/mcp", mcp_asgi, name="mcp_alias")
    application.add_middleware(_McpAliasHeadersMiddleware, logger=logger)
    application.add_middleware(_McpNoStoreMiddleware)

    _base_lifespan = application.router.lifespan_context

    @contextlib.asynccontextmanager
    async def _combined_lifespan(scope_app):
        async with mcp_asgi.lifespan(scope_app), _base_lifespan(scope_app):
            yield

    application.router.lifespan_context = _combined_lifespan

    @application.get("/health", tags=["health"])
    async def health(response: Response) -> dict:
        """Liveness probe: dependency states ride the payload.

        A transient storage-provider failure degrades open (200,
        ``storage.status: degraded``); the endpoint returns 503 only when
        object storage is required or the failure has been sustained.
        """
        storage = await anyio.to_thread.run_sync(application.state.storage_health.snapshot)
        if storage.failed:
            response.status_code = 503
            overall = "unhealthy"
        elif storage.status == STATUS_DEGRADED:
            overall = "degraded"
        else:
            overall = "ok"
        return {
            "status": overall,
            "app": settings.app_name,
            "version": settings.version,
            "storage": storage.payload(),
        }

    @application.get("/ready", tags=["health"])
    async def ready(request: Request, response: Response) -> dict:
        """Readiness probe (plan 64 §1.4): hard checks only, 503 otherwise.

        Hard: boot complete, the datastore is reachable **and at this
        release's Alembic head** (the one-shot migrate job finished), and
        required object storage is available. Soft signals — optional
        storage degradation, Redis, queue age — never flip readiness, so a
        degraded-but-serving instance stays ready while a half-migrated or
        still-booting one is pulled out of rotation.
        """
        checks: dict[str, str] = {}
        boot_complete = bool(getattr(request.app.state, "boot_complete", False))
        checks["boot"] = "complete" if boot_complete else "starting"

        from app.storage.readiness import database_at_head

        db_ready, db_detail = await anyio.to_thread.run_sync(database_at_head)
        checks["database"] = db_detail

        storage = await anyio.to_thread.run_sync(request.app.state.storage_health.snapshot)
        # Required storage is hard; optional/local storage degrades open.
        storage_ready = not (storage.required and storage.status == STATUS_UNAVAILABLE)
        checks["storage"] = storage.payload()["status"]

        ready = boot_complete and db_ready and storage_ready
        if not ready:
            response.status_code = 503
        return {"status": "ready" if ready else "not_ready", "checks": checks}

    shell_router = APIRouter(tags=["health"])

    @shell_router.post("/shell/rendered", status_code=204)
    async def shell_rendered(request: Request) -> None:
        """The web shell's WebKit-sentinel beacon: SPA finished rendering."""
        request.app.state.spa_rendered = True

    application.include_router(shell_router, prefix="/api/v1")

    @application.api_route(
        "/api/v1/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    async def api_fallback(rest: str) -> JSONResponse:
        """Keep unmatched API paths returning JSON 404s instead of the SPA shell."""
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    spa_dist = _find_spa_dist()
    if spa_dist is not None:
        application.mount("/", SpaStaticFiles(directory=spa_dist, html=True), name="spa")
        logger.info("Serving SPA from %s", spa_dist)
    else:
        logger.info("No SPA build found — serving API only")

    return application


app = create_app()
