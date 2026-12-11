from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import (
    create_access_token,
    get_current_owner,
    hash_password,
    verify_password,
)
from app.config import Settings, get_settings
from app.database import get_db
from app.models import Owner
from app.schemas import (
    LoginRequest,
    OwnerResponse,
    TokenResponse,
    UpdateCredentialsRequest,
)


router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    owner = db.query(Owner).filter(Owner.username == payload.username.strip()).first()
    if owner is None or not verify_password(payload.password, owner.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token, expires_in = create_access_token(owner.username, settings)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        username=owner.username,
    )


@router.get("/me", response_model=OwnerResponse)
def get_me(owner: Owner = Depends(get_current_owner)) -> OwnerResponse:
    return OwnerResponse(id=owner.id, username=owner.username)


@router.put("/credentials", response_model=TokenResponse)
def update_credentials(
    payload: UpdateCredentialsRequest,
    owner: Owner = Depends(get_current_owner),
    db: Session = Depends(get_db),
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

    if payload.new_username:
        owner.username = payload.new_username
    if payload.new_password:
        owner.password_hash = hash_password(payload.new_password)

    db.commit()
    db.refresh(owner)

    token, expires_in = create_access_token(owner.username, settings)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        username=owner.username,
    )
