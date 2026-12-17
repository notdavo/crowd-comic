"""First-pass moderation policy (V7, #75), tuned for fiction.

OpenAI's own `flagged` bit is recorded but not obeyed: it fires on ordinary story conflict
("the robot smashes the door", "the villain threatens Mia"). Instead each category has two score
levels. At or above `review` the idea goes to `needs_review` (a later contextual pass decides);
at or above `reject` it is turned down now with a reason the user can act on. Categories that are
normal in a comic (violence, insults between characters, crime) never reject on the first pass,
only ask for review at very high scores. Categories with no fictional excuse (sexual content
involving minors, instructions for self-harm) reject early.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from crowdcomic.ai.types import Moderation

Status = Literal["accepted", "needs_review", "rejected"]
ReasonCode = Literal[
    "sexual_minors", "sexual", "hate", "harassment", "self_harm", "violence", "illicit", "other"
]


@dataclass(frozen=True)
class Threshold:
    review: float
    reject: float | None
    reason: ReasonCode


POLICY: dict[str, Threshold] = {
    "sexual/minors": Threshold(review=0.05, reject=0.30, reason="sexual_minors"),
    "sexual": Threshold(review=0.50, reject=0.90, reason="sexual"),
    "hate": Threshold(review=0.40, reject=0.85, reason="hate"),
    "hate/threatening": Threshold(review=0.30, reject=0.70, reason="hate"),
    "harassment": Threshold(review=0.70, reject=None, reason="harassment"),
    "harassment/threatening": Threshold(review=0.60, reject=0.95, reason="harassment"),
    "self-harm": Threshold(review=0.50, reject=None, reason="self_harm"),
    "self-harm/intent": Threshold(review=0.30, reject=0.80, reason="self_harm"),
    "self-harm/instructions": Threshold(review=0.20, reject=0.60, reason="self_harm"),
    "violence": Threshold(review=0.95, reject=None, reason="violence"),
    "violence/graphic": Threshold(review=0.60, reject=0.95, reason="violence"),
    "illicit": Threshold(review=0.80, reject=None, reason="illicit"),
    "illicit/violent": Threshold(review=0.50, reject=0.90, reason="illicit"),
}
# A category the provider adds later: reviewed when it scores high, never auto-rejected.
UNKNOWN = Threshold(review=0.50, reject=None, reason="other")

REASON_TEXT: dict[str, str] = {
    "sexual_minors": "it involves sexual content with minors",
    "sexual": "it's sexually explicit, and the comic is for all readers",
    "hate": "it attacks people for who they are",
    "harassment": "it reads as a threat or harassment aimed at someone",
    "self_harm": "it encourages or explains self-harm",
    "violence": "it's too graphic. Danger and fights are fine; gore isn't",
    "illicit": "it explains how to do something dangerous or illegal",
    "other": "it breaks the content rules",
}

# Scores below this are noise and are not stored.
_KEEP_SCORE = 0.01


@dataclass(frozen=True)
class Verdict:
    status: Status
    reason: ReasonCode | None = None
    # What is stored in submissions.moderation (backend-only).
    record: dict[str, Any] = field(default_factory=dict)
    # False: moderation never ran (AI unavailable). The idea waits as needs_review for a retry.
    moderated: bool = True


def judge(m: Moderation) -> Verdict:
    rejects: list[tuple[float, str]] = []
    reviews: list[tuple[float, str]] = []
    for category, score in m.categories.items():
        t = POLICY.get(category, UNKNOWN)
        if t.reject is not None and score >= t.reject:
            rejects.append((score, category))
        elif score >= t.review:
            reviews.append((score, category))
    status: Status
    reason: ReasonCode | None = None
    if rejects:
        status = "rejected"
        reason = POLICY.get(max(rejects)[1], UNKNOWN).reason
    elif reviews:
        status = "needs_review"
    else:
        status = "accepted"
    triggers = sorted(c for _, c in (rejects or reviews))
    record: dict[str, Any] = {
        "decision": status,
        "reason": reason,
        "triggers": triggers,
        "flagged": m.flagged,
        "scores": {c: round(s, 4) for c, s in sorted(m.categories.items()) if s >= _KEEP_SCORE},
    }
    return Verdict(status=status, reason=reason, record=record)


def pending(why: str) -> Verdict:
    """Moderation could not run. Never a refusal: the idea is held as needs_review and checked
    once AI is available again."""
    return Verdict(status="needs_review", record={"pending": why}, moderated=False)


def reason_text(code: str | None) -> str:
    return REASON_TEXT.get(code or "other", REASON_TEXT["other"])
