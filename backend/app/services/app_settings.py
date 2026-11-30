"""User-adjustable settings persisted in the database (never secrets).

Each signed-in user has their own settings, stored as ``"<user_id>:<name>"`` rows. Bare ``"<name>"``
rows are the pre-accounts global settings; they act as defaults until a user saves their own.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.models import AppSetting


class UserSettings(BaseModel):
    llm_mode: str = Field("always", pattern="^(always|fallback|off)$")
    date_order: str = Field("DMY", pattern="^(auto|DMY|MDY|YMD)$")  # how ambiguous 01/02/2023 is read: day first
    display_currency: str | None = None  # display preference only — never converts
    auto_crop: bool = True
    tax_presets: list[str] = Field(default_factory=lambda: ["10", "5"])
    custom_units: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=lambda: ["Services", "Materials"])
    default_currency_for_new_items: str | None = None


def load_settings(db: Session, user_id: str | None = None) -> UserSettings:
    prefix = f"{user_id}:" if user_id else None
    data: dict[str, Any] = {}
    for r in db.query(AppSetting).all():
        if ":" not in r.key and r.key in UserSettings.model_fields:
            data[r.key] = r.value  # legacy global default
    if prefix:
        for r in db.query(AppSetting).filter(AppSetting.key.like(f"{prefix}%")).all():
            name = r.key[len(prefix):]
            if name in UserSettings.model_fields:
                data[name] = r.value
    try:
        return UserSettings(**data)
    except Exception:  # noqa: BLE001
        return UserSettings()


def save_settings(db: Session, new: UserSettings, user_id: str) -> UserSettings:
    for name, value in new.model_dump().items():
        key = f"{user_id}:{name}"
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return new
