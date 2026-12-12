from collections.abc import Generator
from fastapi import Depends
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BASE_DIR, Settings, get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def normalize_database_url(database_url: str) -> str:
    """Resolve relative SQLite paths and normalize Postgres URLs for psycopg."""
    if database_url.startswith("postgres://"):
        return "postgresql+psycopg://" + database_url[len("postgres://"):]
    if database_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + database_url[len("postgresql://"):]

    prefix = "sqlite:///"
    if database_url.startswith(prefix) and not database_url.startswith("sqlite:///:memory:"):
        raw_path = database_url[len(prefix):]
        # Avoid altering Windows drive-letter paths or Unix absolute paths
        is_abs = raw_path.startswith("/") or (len(raw_path) >= 2 and raw_path[1] == ":")
        if not is_abs:
            resolved = (BASE_DIR / raw_path).resolve()
            return f"sqlite:///{resolved.as_posix()}"
    return database_url


def create_db_engine(database_url: str):
    normalized = normalize_database_url(database_url)
    connect_args = {}
    engine_kwargs = {"future": True}
    if normalized.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        engine_kwargs["pool_pre_ping"] = True

    engine = create_engine(normalized, connect_args=connect_args, **engine_kwargs)

    if normalized.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


settings = get_settings()
engine = create_db_engine(settings.database_url)
SessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
)


def get_db(
    current_settings: Settings = Depends(get_settings),
) -> Generator[Session | None, None, None]:
    if current_settings.firebase_enabled:
        yield None
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_sqlite_columns(db_engine) -> None:
    """Safely add newly introduced columns on existing SQLite databases."""
    if db_engine.dialect.name != "sqlite":
        return
    inspector = inspect(db_engine)
    tables = inspector.get_table_names()
    with db_engine.begin() as conn:
        if "backup_configs" in tables:
            existing = {col["name"] for col in inspector.get_columns("backup_configs")}
            needed = {
                "google_client_id": "TEXT",
                "google_client_secret": "TEXT",
                "drive_folder_name": "VARCHAR(200)",
            }
            for col_name, col_type in needed.items():
                if col_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE backup_configs ADD COLUMN {col_name} {col_type}")
                    )
        if "quotations" in tables:
            existing_q = {col["name"] for col in inspector.get_columns("quotations")}
            needed_q = {
                "phone": "VARCHAR(30)",
                "venue": "VARCHAR(255)",
                "converted_at": "DATETIME",
            }
            for col_name, col_type in needed_q.items():
                if col_name not in existing_q:
                    conn.execute(
                        text(f"ALTER TABLE quotations ADD COLUMN {col_name} {col_type}")
                    )
