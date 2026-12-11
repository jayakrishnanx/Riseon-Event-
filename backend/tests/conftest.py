import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import ensure_owner_account
from app.config import Settings, get_settings
from app.database import Base, create_db_engine, get_db
from app.main import app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_riseon.db"
    agreements_dir = tmp_path / "generated_agreements"
    agreements_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        owner_username="owner",
        owner_password="test-password-123",
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
        agreements_dir=str(agreements_dir),
    )


@pytest.fixture()
def db_session(test_settings: Settings):
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    session = TestingSessionLocal()
    ensure_owner_account(session, test_settings)
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session, test_settings: Settings):
    def _override_get_db():
        yield db_session

    def _override_get_settings():
        return test_settings

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = _override_get_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        json={"username": "owner", "password": "test-password-123"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
