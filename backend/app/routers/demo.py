"""Settings → Demo management. Plant administrators only, and never a demo session."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import get_current_user
from ..demo_mode import delete_database, save_group, save_user, start_copy, status
from ..demo_scope import demo_active
from .. import models

router = APIRouter(prefix="/demo", tags=["demo"])


def _plant_admin(user: models.User = Depends(get_current_user)) -> models.User:
    if demo_active():
        raise HTTPException(status_code=403, detail="Open demo management from a plant administrator, not the demo account")
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


class DemoUserIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)
    full_name: str = ""


class DemoGroupIn(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


@router.get("/status")
def demo_status(_admin: models.User = Depends(_plant_admin)):
    return status()


@router.post("/user")
def demo_user(payload: DemoUserIn, _admin: models.User = Depends(_plant_admin)):
    return save_user(payload.username, payload.password, payload.full_name)


@router.post("/group")
def demo_group(payload: DemoGroupIn, _admin: models.User = Depends(_plant_admin)):
    return save_group(payload.key, payload.username, payload.password)


@router.post("/copy")
def demo_copy(_admin: models.User = Depends(_plant_admin)):
    return start_copy()


@router.delete("")
def demo_delete(_admin: models.User = Depends(_plant_admin)):
    return delete_database()
