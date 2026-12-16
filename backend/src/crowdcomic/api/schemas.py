from typing import Literal

from pydantic import BaseModel, Field


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    db: Literal["ok", "unavailable", "not_configured"]
    ai_mode: Literal["fake", "real"]
    version: str


class PublicConfig(BaseModel):
    """Settings the browser may see. Never add secrets or budget internals here."""

    max_idea_chars: int = Field(gt=0)
