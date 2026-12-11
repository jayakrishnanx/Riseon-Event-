import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path
import threading
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import ensure_owner_account, hash_password
from app.config import BASE_DIR, get_settings
from app.database import Base, SessionLocal, engine, ensure_sqlite_columns
from app.services.storage import FirestoreStore
from app.routers import agreements as agreements_router
from app.routers import auth as auth_router
from app.routers import backup as backup_router
from app.routers import bookings as bookings_router
from app.routers import calendar as calendar_router
from app.routers import dashboard as dashboard_router
from app.routers import quotations as quotations_router
from app.services.gdrive_backup import google_backup_scheduler_loop


settings = get_settings()
FRONTEND_DIST_DIR = (BASE_DIR.parent / "frontend" / "dist").resolve()
_init_lock = threading.Lock()
_db_initialized = False


def ensure_app_initialized() -> None:
    """Create tables and default owner idempotently across cold starts."""
    global _db_initialized
    if _db_initialized:
        return
    with _init_lock:
        if _db_initialized:
            return
        if settings.firebase_enabled:
            FirestoreStore(settings).ensure_owner(
                settings.owner_username,
                lambda: hash_password(settings.owner_password),
            )
        else:
            Base.metadata.create_all(bind=engine)
            ensure_sqlite_columns(engine)
            db = SessionLocal()
            try:
                ensure_owner_account(db, settings)
            finally:
                db.close()
        _db_initialized = True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not (settings.firebase_enabled and settings.is_serverless):
        ensure_app_initialized()

    scheduler_task = None
    if not settings.is_serverless:
        scheduler_task = asyncio.create_task(
            google_backup_scheduler_loop(SessionLocal, settings)
        )
    try:
        yield
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler_task


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Booking, payment, calendar, and agreement PDF API for Riseon Event Planners.",
    docs_url="/docs",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _ensure_initialized_middleware(request: Request, call_next):
    if not (settings.firebase_enabled and settings.is_serverless):
        ensure_app_initialized()
    return await call_next(request)

app.include_router(auth_router.router)
app.include_router(dashboard_router.router)
app.include_router(bookings_router.router)
app.include_router(calendar_router.router)
app.include_router(backup_router.router)
app.include_router(agreements_router.router)
app.include_router(quotations_router.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    return {"status": "ok", "app": settings.app_name}


if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    icons_dir = FRONTEND_DIST_DIR / "icons"
    if icons_dir.exists():
        app.mount("/icons", StaticFiles(directory=str(icons_dir)), name="icons")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_pwa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="Not found")

        requested = (FRONTEND_DIST_DIR / full_path).resolve()
        if (
            full_path
            and requested.is_file()
            and requested.is_relative_to(FRONTEND_DIST_DIR)
        ):
            media_type = None
            if requested.suffix == ".webmanifest":
                media_type = "application/manifest+json"
            elif requested.suffix == ".js":
                media_type = "application/javascript"
            return FileResponse(path=str(requested), media_type=media_type)

        index_file = FRONTEND_DIST_DIR / "index.html"
        if index_file.exists():
            return FileResponse(path=str(index_file), media_type="text/html")
        raise HTTPException(status_code=404, detail="Frontend build not found")
