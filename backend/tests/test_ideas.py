"""The free, deterministic rules every idea passes before it is stored (V5, #73)."""

import pytest

from crowdcomic.ideas import IdeaRejected, clean_idea, normalize_for_dupes

MAX = 280


def test_whitespace_and_unicode_are_normalized() -> None:
    idea = clean_idea("  Mia  finds\n\na  \uff53\uff45\uff43\uff52\uff45\uff54   door\t ", MAX)
    assert idea.body == "Mia finds a secret door"  # NFKC folds the full-width letters


def test_dupe_form_ignores_case_accents_and_punctuation() -> None:
    a = normalize_for_dupes("Bolt   ÉXPLODES!!")
    b = normalize_for_dupes("bolt explodes.")
    assert a == b == "bolt explodes"


def test_emoji_sequences_are_fine() -> None:
    assert clean_idea("The family 👨‍👩‍👧 arrives at the lab", MAX).body.startswith("The family")


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("short", "too_short"),
        ("          a          ", "too_short"),
        ("?!?!? ?!?!? ?!?!?", "too_short"),  # no words
        ("x" * 3 + " " + "y" * 3, "too_short"),  # 7 chars
        ("Mia " + "a" * 2 + " " + "b" * 280, "too_long"),
        ("See https://evil.example for the plot", "has_url"),
        ("Go to www.example.org now please", "has_url"),
        ("Mia buys crypto at coins.com today", "has_url"),
        ("Visit spam.example.io/x quickly", "has_url"),
        ("Bolt says hiiiiiiii to everyone", "repeated_chars"),
        ("Mia screams !!!!!!!! loudly now", "repeated_chars"),
        ("Bolt hides a ‮reversed‬ word", "bad_chars"),
        ("zero​width sneaky spacing here", "bad_chars"),
        ("null \x00 byte in the middle here", "bad_chars"),
    ],
)
def test_rejections(raw: str, code: str) -> None:
    with pytest.raises(IdeaRejected) as exc:
        clean_idea(raw, MAX)
    assert exc.value.code == code
    assert exc.value.message


@pytest.mark.parametrize(
    "raw",
    [
        "Mia waves.Me too, says Bolt",  # not a link
        "The signal comes from 3.14 km away",
        "Bolt says hiiiii and leaves",  # five in a row is fine
        "Mia: what?! Bolt: beep... boop.",
    ],
)
def test_ordinary_ideas_pass(raw: str) -> None:
    assert clean_idea(raw, MAX).body


def test_limit_is_counted_after_normalizing() -> None:
    body = "a " * 140  # 280 chars of "a " -> 279 after the trailing space is stripped
    assert len(clean_idea(body + "   ", MAX).body) == 279
    with pytest.raises(IdeaRejected):
        clean_idea("a" * 4 + " " + "b" * 5 + "c" * 5, 12)
