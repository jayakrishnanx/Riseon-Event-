from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import (
    create_access_token,
    get_current_owner,
    hash_password,
    verify_password,
)
from app.config import Settings, get_settings
from app.routers.dashboard import build_dashboard_response
from app.schemas import (
    LoginRequest,
    OwnerResponse,
    TokenResponse,
    UpdateCredentialsRequest,
)
from app.services.storage import StorageBackend, get_store


router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    store: StorageBackend = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    username = payload.username.strip()
    owner = store.get_owner_by_username(username)
    if owner is None and settings.firebase_enabled:
        ensured = store.ensure_owner(
            settings.owner_username,
            lambda: hash_password(settings.owner_password),
        )
        if ensured.username == username:
            owner = ensured
    if owner is None or not verify_password(payload.password, owner.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token, expires_in = create_access_token(owner.username, settings)
    dashboard = None
    try:
        dashboard = build_dashboard_response(store)
    except Exception:
        dashboard = None
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        username=owner.username,
        dashboard=dashboard,
    )


@router.get("/me", response_model=OwnerResponse)
def get_me(owner=Depends(get_current_owner)) -> OwnerResponse:
    return OwnerResponse(id=owner.id, username=owner.username)


@router.put("/credentials", response_model=TokenResponse)
def update_credentials(
    payload: UpdateCredentialsRequest,
    owner=Depends(get_current_owner),
    store: StorageBackend = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Allow the owner to change their login username and/or password."""
    if not verify_password(payload.current_password, owner.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    if not payload.new_username and not payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a new username or a new password",
        )

    owner = store.update_owner(
        owner.id,
        username=payload.new_username or None,
        password_hash=hash_password(payload.new_password) if payload.new_password else None,
    )

    token, expires_in = create_access_token(owner.username, settings)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        username=owner.username,
    )
