import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    db: Literal["ok", "unavailable", "not_configured"]
    ai_mode: Literal["fake", "real"]
    version: str


class PublicConfig(BaseModel):
    """Settings the browser may see. Never add secrets or budget internals here."""

    max_idea_chars: int = Field(gt=0)
    # Whether new pages are being made: AI switched off (paused) or not enough budget left for
    # the next step (budget_exhausted). Reading always works either way.
    ai_status: Literal["ok", "paused", "budget_exhausted"]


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


class IdeaIn(BaseModel):
    """A new idea. The real limits (settings-driven length, rules) are applied server-side after
    normalizing; this cap only keeps absurd payloads out."""

    body: Annotated[str, StringConstraints(max_length=2000)]


class Submission(BaseModel):
    """The caller's own idea for a round: the one in play, else their latest rejected one.

    `needs_review`: received and being checked (borderline, or moderation couldn't run yet).
    `rejected`: turned down by moderation; `reason` says why. `attempts_left` is how many more
    ideas the caller may still send this round after rejections (D6)."""

    id: uuid.UUID
    round_id: uuid.UUID
    body: str
    status: Literal["accepted", "needs_review", "rejected"]
    created_at: datetime
    reason: str | None = None
    attempts_left: int = Field(ge=0)
    # After the round closes (V9): the rank of the group this idea joined (1 = the crowd's
    # choice), or null while the ideas aren't grouped yet or if it didn't count.
    cluster_rank: int | None = None


class TickAccepted(BaseModel):
    """POST /internal/tick: the work runs after the response (pg_net doesn't wait long)."""

    accepted: bool
    busy: bool = False


class TickRun(BaseModel):
    """What one tick did (admin run-now and the CLI)."""

    closed: list[str]
    round_id: str | None
    step: str | None
    outcome: str
    status: str | None
    detail: dict[str, Any]


class ModerationRun(BaseModel):
    """Result of moderating ideas that were saved while AI was unavailable (admin)."""

    checked: int
    accepted: int
    needs_review: int
    rejected: int
    stopped: str | None


class ApiErrorBody(BaseModel):
    """`detail` of a rejected submission: a stable `code` for the UI plus a readable message."""

    code: str
    message: str
