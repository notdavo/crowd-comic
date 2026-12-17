import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    db: Literal["ok", "unavailable", "not_configured"]
    ai_mode: Literal["fake", "real"]
    version: str


class PublicConfig(BaseModel):
    """Settings the browser may see. Never add secrets or budget internals here."""

    max_idea_chars: int = Field(gt=0)


class ServerTime(BaseModel):
    """The server's clock, so the browser can correct its own for the round countdown."""

    now: datetime


class Me(BaseModel):
    """The signed-in user's own profile. Only ever returned to that user."""

    id: uuid.UUID
    email: str | None
    display_name: str | None
    role: Literal["user", "admin"]
    created_at: datetime


DisplayName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=2, max_length=32, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class MeUpdate(BaseModel):
    display_name: DisplayName
