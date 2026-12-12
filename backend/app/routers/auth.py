import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, schemas
from .. import ad_directory as ad
from .. import audit
from ..auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_password_strength,
    user_permission_map,
    verify_password,
)
from ..database import get_db
from ..demo_mode import authenticate as demo_authenticate, is_demo_username, remember_password
from ..demo_scope import demo_active, demo_scope

router = APIRouter(prefix="/auth", tags=["auth"])

_last_seen_touch: dict[int, float] = {}
_opened_day: dict[int, object] = {}


def _note_opened(db: Session, user: models.User) -> None:
    """One audit row per account per plant day when the program is opened.

    A still-valid session does not pass through login again, so work activity
    would otherwise show the person as absent. A restart the same day does not
    write a second row.
    """
    today = (datetime.utcnow() + timedelta(minutes=210)).date()
    if _opened_day.get(user.id) == today:
        return
    try:
        start = datetime.combine(today, datetime.min.time()) - timedelta(minutes=210)
        already = (
            db.query(models.AuditLog.id)
            .filter(
                models.AuditLog.user_id == user.id,
                models.AuditLog.action == "visit",
                models.AuditLog.created_at >= start,
                models.AuditLog.created_at < start + timedelta(days=1),
            )
            .first()
        )
        if already:
            _opened_day[user.id] = today
            return
        audit.log_auth_event(
            action="visit",
            username=user.username,
            success=True,
            summary="Opened the program",
            user_id=user.id,
            user_role=user.role,
        )
        _opened_day[user.id] = today
    except Exception:
        return


def mark_seen(db: Session, user: models.User) -> None:
    """Remember that this account is using the program. Writes at most twice a minute."""
    _note_opened(db, user)
    now = time.monotonic()
    if now - _last_seen_touch.get(user.id, 0) < 30:
        return
    _last_seen_touch[user.id] = now
    user.last_seen_at = datetime.now()
    db.commit()


def _plant_user(db: Session, username: str) -> models.User | None:
    """The plant account for this login, ignoring capitalisation of the letters."""
    name = (username or "").strip()
    if not name:
        return None
    user = db.query(models.User).filter(models.User.username == name).first()
    if user:
        return user
    normalized = ad.normalize_username(name)
    if normalized and normalized != name:
        user = db.query(models.User).filter(models.User.username == normalized).first()
        if user:
            return user
    folded = name.casefold()
    rows = db.query(models.User).filter(func.lower(models.User.username) == folded).all()
    if len(rows) == 1:
        return rows[0]
    return None


def _local_login(db: Session, username: str, password: str) -> models.User | None:
    user = _plant_user(db, username)
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        return None
    return user


def _ua(request: Request) -> str | None:
    return (request.headers.get("user-agent") or "")[:255] or None


def _named(db: Session, username: str) -> models.User | None:
    return _plant_user(db, username)


def _has_plant_account(db: Session, username: str) -> bool:
    """True when any plant user matches, even if the capital letters differ."""
    if _plant_user(db, username) is not None:
        return True
    name = (username or "").strip()
    if not name:
        return False
    return db.query(models.User.id).filter(func.lower(models.User.username) == name.casefold()).first() is not None


def _demo_response(identity: dict, request: Request) -> schemas.TokenResponse:
    class _Account:
        pass

    user = _Account()
    user.id = identity["id"]
    user.username = identity["username"]
    user.role = identity["role"]
    token = demo_scope.set(True)
    try:
        audit.log_auth_event(
            action="login",
            username=user.username,
            success=True,
            summary="Login on the demo database",
            user_id=user.id,
            user_role=user.role,
            ip_address=audit.parse_client_ip(request),
            user_agent=_ua(request),
            details={"auth_source": "demo"},
        )
    finally:
        demo_scope.reset(token)
    return schemas.TokenResponse(access_token=create_access_token(user, demo=True))


def _extra_demo(db: Session, username: str, password: str, request: Request) -> schemas.TokenResponse | None:
    """A user created inside the demo database, with no plant account of the same name."""
    if _has_plant_account(db, username):
        return None
    found = demo_authenticate(username, password)
    if not found:
        return None
    return _demo_response(found, request)


@router.get("/directory")
def directory_login_hint():
    return ad.login_hint()


@router.post("/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    username = (payload.username or "").strip()
    ip = audit.parse_client_ip(request)
    ua = _ua(request)
    # A plant account wins over the demo copy. A different capital letter is still that person.
    if is_demo_username(username) and not _has_plant_account(db, username):
        found = demo_authenticate(username, payload.password)
        if not found:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
        return _demo_response(found, request)
    hint = ad.login_hint()
    if hint["enabled"]:
        try:
            info = ad.authenticate_ad(username, payload.password)
            user = ad.provision_ad_user(db, username, info.get("display_name"))
            audit.log_auth_event(
                action="login",
                username=user.username,
                success=True,
                summary="Login via Active Directory",
                user_id=user.id,
                user_role=user.role,
                ip_address=ip,
                user_agent=ua,
                details={"auth_source": "ad"},
            )
            return schemas.TokenResponse(access_token=create_access_token(user))
        except PermissionError as exc:
            if hint["allow_local_fallback"]:
                user = _local_login(db, username, payload.password)
                if user:
                    audit.log_auth_event(
                        action="login",
                        username=user.username,
                        success=True,
                        summary="Login via local fallback (AD denied)",
                        user_id=user.id,
                        user_role=user.role,
                        ip_address=ip,
                        user_agent=ua,
                        details={"auth_source": "local", "ad_error": str(exc)},
                    )
                    return schemas.TokenResponse(access_token=create_access_token(user))
            extra = _extra_demo(db, username, payload.password, request)
            if extra:
                return extra
            audit.log_auth_event(
                action="login_failed",
                username=username,
                success=False,
                summary="Login failed (Active Directory)",
                ip_address=ip,
                user_agent=ua,
                details={"detail": str(exc)},
            )
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            if hint["allow_local_fallback"]:
                user = _local_login(db, username, payload.password)
                if user:
                    audit.log_auth_event(
                        action="login",
                        username=user.username,
                        success=True,
                        summary="Login via local fallback (AD unreachable)",
                        user_id=user.id,
                        user_role=user.role,
                        ip_address=ip,
                        user_agent=ua,
                        details={"auth_source": "local"},
                    )
                    return schemas.TokenResponse(access_token=create_access_token(user))
            extra = _extra_demo(db, username, payload.password, request)
            if extra:
                return extra
            audit.log_auth_event(
                action="login_failed",
                username=username,
                success=False,
                summary="Login failed (AD unreachable)",
                ip_address=ip,
                user_agent=ua,
                details={"detail": str(exc)},
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Active Directory is unreachable: {exc}",
            ) from exc

    user = _local_login(db, username, payload.password)
    if not user:
        extra = _extra_demo(db, username, payload.password, request)
        if extra:
            return extra
        audit.log_auth_event(
            action="login_failed",
            username=username,
            success=False,
            summary="Login failed (invalid credentials)",
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    audit.log_auth_event(
        action="login",
        username=user.username,
        success=True,
        summary="Login via local account",
        user_id=user.id,
        user_role=user.role,
        ip_address=ip,
        user_agent=ua,
        details={"auth_source": getattr(user, "auth_source", "local") or "local"},
    )
    return schemas.TokenResponse(access_token=create_access_token(user))


@router.get("/me", response_model=schemas.MeResponse)
def me(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    role_name = None
    if user.role_id:
        role = db.query(models.AppRole).filter(models.AppRole.id == user.role_id).first()
        role_name = role.name if role else None
    plant = db.query(models.PlantSettings).first()
    idle = 30
    if plant is not None:
        try:
            idle = max(0, int(getattr(plant, "session_idle_minutes", 30) or 0))
        except (TypeError, ValueError):
            idle = 30
    mark_seen(db, user)
    return schemas.MeResponse(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        role_id=user.role_id,
        role_name=role_name,
        is_active=user.is_active,
        created_at=user.created_at,
        auth_source=getattr(user, "auth_source", "local") or "local",
        permissions=user_permission_map(db, user),
        session_idle_minutes=idle,
        demo=demo_active(),
    )


@router.post("/ping")
def ping(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    mark_seen(db, user)
    return {"ok": True}


@router.post("/change-password")
def change_password(
    payload: schemas.ChangePasswordRequest,
    request: Request,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if getattr(user, "auth_source", "local") == "ad":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account uses Active Directory. Change the password in Windows / AD, not here.",
        )
    if not verify_password(payload.current_password, user.password_hash):
        audit.log_auth_event(
            action="password_change_failed",
            username=user.username,
            success=False,
            summary="Password change failed (wrong current password)",
            user_id=user.id,
            user_role=user.role,
            ip_address=audit.parse_client_ip(request),
            user_agent=_ua(request),
        )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    require_password_strength(payload.new_password, username=user.username)
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must be different from the current password")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    if demo_active():
        remember_password(user.username, user.password_hash, password=payload.new_password)
    audit.log_auth_event(
        action="password_change",
        username=user.username,
        success=True,
        summary="Password changed",
        user_id=user.id,
        user_role=user.role,
        ip_address=audit.parse_client_ip(request),
        user_agent=_ua(request),
    )
    return {"ok": True}
