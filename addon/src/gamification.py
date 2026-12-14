"""Gamification rules.

Pure functions only - no Flask, no database, no clock reads. Everything that
depends on "now" is passed in as an argument, so the whole rule set is testable
without a server and without mocking the calendar.

The numbers here are deliberate (see ZADANI-trenink.md section 4.3). If you
change one, change it here and let the tests tell you what broke.
"""

from __future__ import annotations

import datetime

# --- XP --------------------------------------------------------------------

XP_FIRST_TRY = 10
XP_SECOND_TRY = 5
XP_THIRD_AND_LATER = 2


def xp_for_note(attempts: int) -> int:
    """XP for hitting one note, given how many tries it took.

    A wrong attempt still earns something - the point is to keep a beginner
    playing, not to punish them for missing.
    """
    if attempts < 1:
        raise ValueError("attempts must be >= 1 (a note cannot be hit zero times)")
    if attempts == 1:
        return XP_FIRST_TRY
    if attempts == 2:
        return XP_SECOND_TRY
    return XP_THIRD_AND_LATER


def xp_for_note_sequence(attempts_per_note: list[int]) -> int:
    """Total XP for a run of notes, one entry per note = tries it took."""
    return sum(xp_for_note(a) for a in attempts_per_note)


# How much credit a note gets towards accuracy depending on how many tries it
# took. Mirrors accuracy() in app/static/app.js - if you change one, change both.
NOTE_CREDIT = {1: 1.0, 2: 0.6}
NOTE_CREDIT_FLOOR = 0.3


def accuracy_from_attempts(attempts_per_note: list[int], total_notes: int) -> float:
    """Accuracy 0..1 from the per-note attempt counts.

    total_notes is how many notes the lesson has, not how many were attempted -
    a run that stopped on hearts must not look perfect just because its short
    list of attempted notes was all first-try.
    """
    if total_notes <= 0:
        return 0.0
    credit = sum(NOTE_CREDIT.get(a, NOTE_CREDIT_FLOOR) for a in attempts_per_note)
    return min(1.0, credit / total_notes)


# --- stars -----------------------------------------------------------------

STAR_THRESHOLDS = ((0.95, 3), (0.80, 2), (0.60, 1))
CLEAN_FINAL_THIRD_REQUIRED_FOR_THREE = True


def stars_for(accuracy: float, mistakes_in_final_third: int = 0) -> int:
    """0-3 stars for one attempt.

    accuracy is 0..1. Three stars additionally require a clean final third:
    a run that is perfect until the end and then falls apart was not learned,
    it was fluked through the easy part.
    """
    if not 0.0 <= accuracy <= 1.0:
        raise ValueError("accuracy must be between 0 and 1")

    for threshold, stars in STAR_THRESHOLDS:
        if accuracy >= threshold:
            if stars == 3 and CLEAN_FINAL_THIRD_REQUIRED_FOR_THREE:
                return 3 if mistakes_in_final_third == 0 else 2
            return stars
    return 0


# --- levels ----------------------------------------------------------------

XP_PER_LEVEL_FACTOR = 50


def level_for(xp: int) -> int:
    """level = floor(sqrt(xp / 50)) + 1.

    Starts at 1 with zero XP, grows fast at first and then stretches out, so a
    beginner gets early wins and a long curve does not need new content.
    """
    if xp < 0:
        raise ValueError("xp must not be negative")
    return int((xp / XP_PER_LEVEL_FACTOR) ** 0.5) + 1


def level_threshold(level: int) -> int:
    """XP needed to reach the start of `level`."""
    if level < 1:
        raise ValueError("level starts at 1")
    return (level - 1) ** 2 * XP_PER_LEVEL_FACTOR


def level_progress(xp: int) -> dict:
    """Everything the UI needs to draw the XP bar."""
    level = level_for(xp)
    floor_xp = level_threshold(level)
    next_xp = level_threshold(level + 1)
    span = next_xp - floor_xp
    return {
        "level": level,
        "xp": xp,
        "level_floor_xp": floor_xp,
        "next_level_xp": next_xp,
        "xp_into_level": xp - floor_xp,
        "xp_needed": span,
        "ratio": (xp - floor_xp) / span if span else 0.0,
    }


# --- streaks ---------------------------------------------------------------

def _as_date(value) -> datetime.date:
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        return datetime.date.fromisoformat(value[:10])
    raise TypeError(f"cannot read a date from {value!r}")


def practice_days_from(events) -> list[datetime.date]:
    """Unique local calendar days on which anything was practised, ascending.

    Events carry the date computed in the *browser's* timezone (the client
    sends it), because a streak is about the user's evenings, not about UTC.
    """
    return sorted({_as_date(e) for e in events})


def current_streak(days, today) -> int:
    """Consecutive practice days ending today or yesterday.

    Yesterday counts on purpose: at 00:05 the user has not practised "today"
    yet and should not watch their streak burn down overnight.
    """
    days = practice_days_from(days)
    if not days:
        return 0
    today = _as_date(today)
    if days[-1] not in (today, today - datetime.timedelta(days=1)):
        return 0

    streak = 1
    cursor = days[-1]
    for day in reversed(days[:-1]):
        if day == cursor - datetime.timedelta(days=1):
            streak += 1
            cursor = day
        elif day == cursor:
            continue
        else:
            break
    return streak


def best_streak(days) -> int:
    """Longest run of consecutive days ever recorded."""
    days = practice_days_from(days)
    if not days:
        return 0
    best = run = 1
    for prev, day in zip(days, days[1:]):
        run = run + 1 if day == prev + datetime.timedelta(days=1) else 1
        best = max(best, run)
    return best


# --- hearts ----------------------------------------------------------------

STARTING_HEARTS = 3


def hearts_left(mistakes: int) -> int:
    """Hearts never go below zero; the lesson just restarts. See `attempt_lost`."""
    return max(0, STARTING_HEARTS - mistakes)


def lesson_failed(mistakes: int) -> bool:
    return hearts_left(mistakes) <= 0


def attempt_survives_failure(previous_best_stars: int, previous_best_accuracy: float,
                             previous_xp: int) -> dict:
    """What the user KEEPS when they run out of hearts.

    Deliberately unchanged: XP, stars and accuracy are never taken away.
    Failing a lesson must not cost progress, only time - otherwise the app
    punishes exactly the person it is trying to teach.
    """
    return {
        "best_stars": previous_best_stars,
        "best_accuracy": previous_best_accuracy,
        "xp_kept": previous_xp,
    }


# --- badges ----------------------------------------------------------------

BADGES = [
    {
        "id": "first-note",
        "name": "První nota",
        "hint": "Zahraj první notu v jakékoli lekci.",
        "check": lambda s: s["total_attempts"] >= 1,
    },
    {
        "id": "first-lesson",
        "name": "Hotová lekce",
        "hint": "Dokonči svou první lekci aspoň na 1 hvězdu.",
        "check": lambda s: s["lessons_completed"] >= 1,
    },
    {
        "id": "perfect",
        "name": "Poprvé 100 %",
        "hint": "Zahraj lekci bez jediné chyby.",
        "check": lambda s: s["best_accuracy"] >= 1.0,
    },
    {
        "id": "three-stars",
        "name": "Tři hvězdy",
        "hint": "Získej 3 hvězdy - 95 % a čistou poslední třetinu.",
        "check": lambda s: s["three_star_count"] >= 1,
    },
    {
        "id": "ten-stars",
        "name": "Deset hvězd",
        "hint": "Nasbírej 10 hvězd celkem.",
        "check": lambda s: s["total_stars"] >= 10,
    },
    {
        "id": "streak-3",
        "name": "Tři dny v řadě",
        "hint": "Cvič tři dny po sobě.",
        "check": lambda s: s["streak"] >= 3,
    },
    {
        "id": "streak-7",
        "name": "Týden v řadě",
        "hint": "Cvič sedm dní po sobě.",
        "check": lambda s: s["streak"] >= 7,
    },
    {
        "id": "streak-30",
        "name": "Měsíc v řadě",
        "hint": "Cvič třicet dní po sobě.",
        "check": lambda s: s["streak"] >= 30,
    },
    {
        "id": "xp-500",
        "name": "500 XP",
        "hint": "Nasbírej 500 XP.",
        "check": lambda s: s["xp"] >= 500,
    },
    {
        "id": "xp-2000",
        "name": "2000 XP",
        "hint": "Nasbírej 2000 XP.",
        "check": lambda s: s["xp"] >= 2000,
    },
    {
        "id": "level-10",
        "name": "Level 10",
        "hint": "Dostaň se na 10. level.",
        "check": lambda s: s["level"] >= 10,
    },
    {
        "id": "chord-mode",
        "name": "Akordy",
        "hint": "Dokonči lekci z modulu Akordy.",
        "check": lambda s: "m4" in s["modules_touched"],
    },
    {
        "id": "arpeggiator",
        "name": "Arpeggiator",
        "hint": "Dokonči lekci z modulu Arpeggiator.",
        "check": lambda s: "m5" in s["modules_touched"],
    },
    {
        "id": "pads",
        "name": "Bicí pod prsty",
        "hint": "Dokonči lekci z modulu Pady a bicí.",
        "check": lambda s: "m6" in s["modules_touched"],
    },
    {
        "id": "both-hands",
        "name": "Obě ruce",
        "hint": "Zahraj písničku oběma rukama.",
        "check": lambda s: s["both_hands_songs"] >= 1,
    },
    {
        "id": "import-midi",
        "name": "Vlastní cover",
        "hint": "Nahraj si vlastní MIDI soubor.",
        "check": lambda s: s["imported_midi"] >= 1,
    },
]


def evaluate_badges(stats: dict, already_earned) -> list[str]:
    """Ids of badges earned by this stats snapshot and not yet owned.

    Never removes a badge: the returned list is a pure function of the current
    stats, so a later snapshot that no longer satisfies a condition cannot take
    an earned badge away.
    """
    earned = set(already_earned)
    return [b["id"] for b in BADGES if b["id"] not in earned and b["check"](stats)]


def badge_by_id(badge_id: str) -> dict | None:
    return next((b for b in BADGES if b["id"] == badge_id), None)
