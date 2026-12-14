"""SQLite storage.

The database is the source of truth for progress - not the browser. It lives
on the mounted /data volume in the container, so it survives an add-on update,
and it survives the user clearing their browser data.

One deliberate rule: XP for a lesson is the BEST run, not the sum of all runs.
Replaying a three-star lesson should not be the fastest way to level up.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager

import gamification

# gunicorn runs one worker with several threads (gthread). sqlite3 connections
# are bound to the thread that created them unless check_same_thread=False,
# and the connection is created once in create_app(). A single process-wide
# lock keeps those threads from interleaving a transaction.
_LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id   TEXT    NOT NULL,
    song_id     TEXT,
    accuracy    REAL    NOT NULL,
    xp          INTEGER NOT NULL,
    stars       INTEGER NOT NULL,
    mistakes    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL,       -- ISO-8601 UTC
    local_date  TEXT    NOT NULL        -- YYYY-MM-DD in the player's timezone
);
CREATE INDEX IF NOT EXISTS idx_attempts_lesson ON attempts(lesson_id);
CREATE INDEX IF NOT EXISTS idx_attempts_date   ON attempts(local_date);

CREATE TABLE IF NOT EXISTS lesson_progress (
    lesson_id     TEXT PRIMARY KEY,
    best_stars    INTEGER NOT NULL DEFAULT 0,
    best_accuracy REAL    NOT NULL DEFAULT 0,
    attempts      INTEGER NOT NULL DEFAULT 0,
    xp_total      INTEGER NOT NULL DEFAULT 0,   -- best run, not the sum
    completed_at  TEXT
);

CREATE TABLE IF NOT EXISTS badges (
    badge_id  TEXT PRIMARY KEY,
    earned_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS midi_imports (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or os.environ.get("APP_DB", "minilab.db")
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def cursor(conn: sqlite3.Connection):
    """Transaction scope - commits on success, rolls back on any exception."""
    with _LOCK:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


# --- writes ----------------------------------------------------------------

def record_attempt(conn, *, lesson_id: str, song_id: str | None, accuracy: float,
                   xp: int, stars: int, mistakes: int, local_date: str,
                   created_at: str) -> dict:
    """Store one attempt and fold it into the lesson progress.

    Returns what changed, so the API can tell the UI whether this run was a
    personal best (and therefore how much XP the level actually gained).
    """
    with cursor(conn):
        conn.execute(
            """INSERT INTO attempts
               (lesson_id, song_id, accuracy, xp, stars, mistakes,
                created_at, local_date)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (lesson_id, song_id, accuracy, xp, stars, mistakes,
             created_at, local_date),
        )

        previous = conn.execute(
            "SELECT * FROM lesson_progress WHERE lesson_id = ?", (lesson_id,)
        ).fetchone()

        if previous is None:
            conn.execute(
                """INSERT INTO lesson_progress
                   (lesson_id, best_stars, best_accuracy, attempts, xp_total,
                    completed_at)
                   VALUES (?, ?, ?, 1, ?, ?)""",
                (lesson_id, stars, accuracy, xp,
                 created_at if stars >= 1 else None),
            )
            return {"new_best_stars": stars > 0, "new_best_accuracy": True,
                    "xp_gained": xp, "first_completion": stars >= 1}

        best_stars = max(previous["best_stars"], stars)
        best_accuracy = max(previous["best_accuracy"], accuracy)
        best_xp = max(previous["xp_total"], xp)
        completed = previous["completed_at"]
        if completed is None and stars >= 1:
            completed = created_at

        conn.execute(
            """UPDATE lesson_progress
                  SET best_stars = ?, best_accuracy = ?, attempts = attempts + 1,
                      xp_total = ?, completed_at = ?
                WHERE lesson_id = ?""",
            (best_stars, best_accuracy, best_xp, completed, lesson_id),
        )

        return {
            "new_best_stars": stars > previous["best_stars"],
            "new_best_accuracy": accuracy > previous["best_accuracy"],
            # XP only ever grows by the improvement, so replays cannot farm it.
            "xp_gained": max(0, best_xp - previous["xp_total"]),
            "first_completion": previous["completed_at"] is None and stars >= 1,
        }


def award_badges(conn, badge_ids, now: str) -> list[str]:
    """Insert badges, ignoring ones already owned. Returns the ones inserted."""
    newly = []
    with cursor(conn):
        for badge_id in badge_ids:
            cur = conn.execute(
                "INSERT OR IGNORE INTO badges (badge_id, earned_at) VALUES (?, ?)",
                (badge_id, now),
            )
            if cur.rowcount:
                newly.append(badge_id)
    return newly


def set_setting(conn, key: str, value: str) -> None:
    with cursor(conn):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_setting(conn, key: str, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def record_midi_import(conn, name: str, now: str) -> int:
    with cursor(conn):
        cur = conn.execute(
            "INSERT INTO midi_imports (name, created_at) VALUES (?, ?)", (name, now)
        )
    return int(cur.lastrowid)


# --- reads -----------------------------------------------------------------

def lesson_progress(conn) -> dict:
    rows = conn.execute("SELECT * FROM lesson_progress").fetchall()
    return {
        r["lesson_id"]: {
            "best_stars": r["best_stars"],
            "best_accuracy": r["best_accuracy"],
            "attempts": r["attempts"],
            "xp_total": r["xp_total"],
            "completed_at": r["completed_at"],
        }
        for r in rows
    }


def earned_badges(conn) -> dict:
    rows = conn.execute("SELECT badge_id, earned_at FROM badges").fetchall()
    return {r["badge_id"]: r["earned_at"] for r in rows}


def practice_dates(conn) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT local_date FROM attempts ORDER BY local_date"
    ).fetchall()
    return [r["local_date"] for r in rows]


def recent_attempts(conn, limit: int = 30) -> list[dict]:
    rows = conn.execute(
        """SELECT lesson_id, song_id, accuracy, xp, stars, mistakes,
                  created_at, local_date
             FROM attempts ORDER BY id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def total_xp(conn) -> int:
    """Sum of the best run per lesson - see the module docstring."""
    row = conn.execute("SELECT COALESCE(SUM(xp_total), 0) AS xp FROM lesson_progress")
    return int(row.fetchone()["xp"])


def counts(conn) -> dict:
    row = conn.execute(
        """SELECT
             (SELECT COUNT(*) FROM attempts)                            AS total_attempts,
             (SELECT COUNT(*) FROM lesson_progress WHERE best_stars > 0) AS lessons_completed,
             (SELECT COALESCE(SUM(best_stars), 0) FROM lesson_progress) AS total_stars,
             (SELECT COUNT(*) FROM lesson_progress WHERE best_stars = 3) AS three_star_count,
             (SELECT COALESCE(MAX(best_accuracy), 0) FROM lesson_progress) AS best_accuracy,
             (SELECT COUNT(*) FROM midi_imports)                        AS imported_midi
        """
    ).fetchone()
    return dict(row)


def stats(conn, today: str, curriculum_index: dict) -> dict:
    """The full snapshot the gamification rules and the UI both need."""
    base = counts(conn)
    xp = total_xp(conn)
    days = practice_dates(conn)

    # Which module each finished lesson belongs to, so badges like "arpeggiator"
    # can be awarded without hard-coding lesson ids in the rules module.
    touched = set()
    for lesson_id, prog in lesson_progress(conn).items():
        entry = curriculum_index.get(lesson_id)
        if entry and prog["best_stars"] >= 1:
            touched.add(entry["module_id"])

    both_hands = 0
    for lesson_id, prog in lesson_progress(conn).items():
        entry = curriculum_index.get(lesson_id) or {}
        if entry.get("hands") == "both" and prog["best_stars"] >= 1:
            both_hands += 1

    return {
        **base,
        "xp": xp,
        "level": gamification.level_for(xp),
        "streak": gamification.current_streak(days, today),
        "best_streak": gamification.best_streak(days),
        "practice_days": len(days),
        "modules_touched": sorted(touched),
        "both_hands_songs": both_hands,
    }
