"""Rules for a submitted idea (V5, #73). Deterministic and free: no model is involved here.

`clean_idea` turns raw input into what is stored and shown (`body`) plus a folded form used to
spot word-for-word duplicates in a round (`body_norm`), or raises `IdeaRejected` with a code the
frontend can map to a message.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

MIN_IDEA_CHARS = 10
MIN_WORD_CHARS = 5  # letters/digits, so ten punctuation marks are not an idea
MAX_REPEAT = 5  # the same character more than this many times in a row is spam

RejectCode = Literal["too_short", "too_long", "has_url", "repeated_chars", "bad_chars"]

_WS = re.compile(r"\s+")
_REPEAT = re.compile(rf"(\S)\1{{{MAX_REPEAT},}}")
# Bare domains: only TLDs that rarely end a word in a story, so "waves.Me too" is not a link.
_TLDS = "com|net|org|io|gg|ly|xyz|ru|cn|tk|info|biz"
_URL = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://)"  # any scheme://
    r"|(?:\bwww\.)"
    rf"|(?:\b[a-z0-9-]+\.(?:{_TLDS})\b)",  # example.com, shop.example.io/x
    re.IGNORECASE,
)
_NOT_WORD = re.compile(r"[\W_]+", re.UNICODE)


class IdeaRejected(ValueError):
    def __init__(self, code: RejectCode, message: str) -> None:
        super().__init__(message)
        self.code: RejectCode = code
        self.message = message


@dataclass(frozen=True)
class CleanIdea:
    body: str
    body_norm: str


_ZWJ = "\u200d"  # joins emoji sequences (e.g. family emoji): allowed


def _bad_char(ch: str) -> bool:
    # Control, format (zero-width, bidi overrides), private-use and unassigned code points.
    return ch != _ZWJ and unicodedata.category(ch) in {"Cc", "Cf", "Co", "Cn", "Cs"}


def clean_idea(raw: str, max_chars: int) -> CleanIdea:
    text = unicodedata.normalize("NFKC", raw)
    # Whitespace (newlines included) collapses to single spaces before the control-char check.
    text = _WS.sub(" ", text).strip()
    if any(_bad_char(ch) for ch in text):
        raise IdeaRejected("bad_chars", "Your idea contains characters that aren't allowed.")
    if len(text) < MIN_IDEA_CHARS:
        raise IdeaRejected("too_short", f"Write at least {MIN_IDEA_CHARS} characters.")
    if len(text) > max_chars:
        raise IdeaRejected("too_long", f"Keep it to {max_chars} characters or fewer.")
    if _URL.search(text):
        raise IdeaRejected("has_url", "Links aren't allowed. Describe the idea in words.")
    if _REPEAT.search(text):
        raise IdeaRejected("repeated_chars", "Too many repeated characters in a row.")
    norm = normalize_for_dupes(text)
    if len(norm.replace(" ", "")) < MIN_WORD_CHARS:
        raise IdeaRejected("too_short", "Describe your idea in words.")
    return CleanIdea(body=text, body_norm=norm)


def normalize_for_dupes(text: str) -> str:
    """Case, accents, punctuation and spacing don't make an idea different."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    no_marks = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return _NOT_WORD.sub(" ", no_marks).strip()
