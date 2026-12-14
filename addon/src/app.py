"""Flask app: serves the player and the progress API.

Sound and MIDI live in the browser on purpose - a network round trip between a
key press and a note would make this unusable. The server only holds the plan,
the progress and the stats.

Ingress note: Home Assistant serves this under /api/hassio_ingress/<token>/.
The path itself starts with /api/, so a naive prefix rewrite doubles it. The
frontend therefore builds its API base from location.pathname at runtime, and
nothing in the HTML uses absolute paths.
"""

from __future__ import annotations

import datetime
import json
import os

from flask import Flask, jsonify, request, send_from_directory

import db
import gamification

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
STATIC = os.path.join(BASE, "static")


def load_json(name: str) -> dict:
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


CURRICULUM = load_json("curriculum.json")
SONGS = load_json("songs.json")

# lesson_id -> {module_id, hands, ...} so the rules module never has to know
# how the plan is laid out.
LESSON_INDEX = {
    lesson["id"]: {"module_id": module["id"], **lesson}
    for module in CURRICULUM["modules"]
    for lesson in module["lessons"]
}
SONGS_BY_ID = {s["id"]: s for s in SONGS["songs"]}


def utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    conn = db.connect(db_path)
    db.init(conn)

    app.config["DB"] = conn

    # --- static -----------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, "version": app_version()})

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/<path:filename>")
    def static_files(filename: str):
        # Anything not matched above is either a real file in static/ or a
        # client-side route, which index.html handles.
        full = os.path.join(STATIC, filename)
        if os.path.isfile(full):
            return send_from_directory(STATIC, filename)
        return send_from_directory(STATIC, "index.html")

    # --- plan -------------------------------------------------------------
    @app.get("/api/plan")
    def api_plan():
        progress = db.lesson_progress(conn)
        modules = build_plan(progress)
        return jsonify(
            {
                "modules": modules,
                "songs": [
                    {
                        "id": s["id"],
                        "title": s["title"],
                        "level": s["level"],
                        "notes_count": len(s["notes"]),
                    }
                    for s in SONGS["songs"]
                ],
                "progress": progress,
            }
        )

    @app.get("/api/songs/<song_id>")
    def api_song(song_id: str):
        song = SONGS_BY_ID.get(song_id)
        if song is None:
            return jsonify({"error": "unknown song"}), 404
        return jsonify(song)

    # --- progress ---------------------------------------------------------
    @app.post("/api/attempt")
    def api_attempt():
        payload = request.get_json(silent=True) or {}
        try:
            lesson_id = str(payload["lesson_id"])
            accuracy = float(payload["accuracy"])
            mistakes = int(payload.get("mistakes", 0))
            mistakes_final_third = int(payload.get("mistakes_final_third", 0))
            attempts_per_note = [int(x) for x in payload.get("attempts_per_note", [])]
            local_date = str(payload.get("local_date") or "")[:10]
        except (KeyError, TypeError, ValueError) as exc:
            return jsonify({"error": f"bad payload: {exc}"}), 400

        lesson = LESSON_INDEX.get(lesson_id)
        if lesson is None:
            return jsonify({"error": f"unknown lesson {lesson_id}"}), 404
        if not 0.0 <= accuracy <= 1.0:
            return jsonify({"error": "accuracy must be 0..1"}), 400
        try:
            parsed_date = datetime.date.fromisoformat(local_date)
        except ValueError:
            return jsonify({"error": "local_date must be YYYY-MM-DD"}), 400
        if len(local_date) != 10 or str(parsed_date) != local_date:
            return jsonify({"error": "local_date must be YYYY-MM-DD"}), 400

        if attempts_per_note:
            xp = gamification.xp_for_note_sequence(attempts_per_note)
            # The server recomputes accuracy instead of trusting the payload:
            # a client that always claims 100 % would otherwise get 3 stars
            # for a run that took ten tries per note.
            if lesson.get("mode") in ("song", "scale", "notes"):
                denom = max(int(lesson.get("note_count") or 0), len(attempts_per_note))
            else:
                denom = len(attempts_per_note)
            accuracy = gamification.accuracy_from_attempts(attempts_per_note, denom)
        else:
            # No per-note detail (e.g. a free-play lesson): fall back to XP
            # proportional to clean notes, so the number stays comparable.
            note_count = max(1, int(lesson.get("note_count") or 1))
            xp = int(round(note_count * accuracy * gamification.XP_FIRST_TRY))

        stars = gamification.stars_for(accuracy, mistakes_final_third)
        if gamification.lesson_failed(mistakes):
            stars = 0

        now = utcnow()
        song_id = lesson.get("song_id")
        outcome = db.record_attempt(
            conn,
            lesson_id=lesson_id,
            song_id=song_id,
            accuracy=accuracy,
            xp=xp,
            stars=stars,
            mistakes=mistakes,
            local_date=local_date,
            created_at=now,
        )

        snapshot = db.stats(conn, local_date, LESSON_INDEX)
        newly = db.award_badges(
            conn, gamification.evaluate_badges(snapshot, db.earned_badges(conn)), now
        )
        snapshot = db.stats(conn, local_date, LESSON_INDEX)

        return jsonify(
            {
                "xp_this_run": xp,
                "stars": stars,
                "outcome": outcome,
                "stats": snapshot,
                "new_badges": [
                    {"id": b, **{k: v for k, v in (gamification.badge_by_id(b) or {}).items()
                                 if k != "check"}}
                    for b in newly
                ],
                "failed": gamification.lesson_failed(mistakes),
            }
        )

    @app.get("/api/stats")
    def api_stats():
        today = request.args.get("today") or datetime.date.today().isoformat()
        snapshot = db.stats(conn, today, LESSON_INDEX)
        badges = db.earned_badges(conn)
        return jsonify(
            {
                "stats": snapshot,
                "level": gamification.level_progress(snapshot["xp"]),
                "earned_badges": badges,
                "all_badges": [
                    {k: v for k, v in b.items() if k != "check"}
                    for b in gamification.BADGES
                ],
                "recent": db.recent_attempts(conn),
            }
        )

    @app.post("/api/settings")
    def api_settings():
        payload = request.get_json(silent=True) or {}
        for key, value in payload.items():
            db.set_setting(conn, str(key), json.dumps(value))
        return jsonify({"ok": True})

    @app.get("/api/settings")
    def api_get_settings():
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return jsonify({r["key"]: json.loads(r["value"]) for r in rows})

    @app.post("/api/imports")
    def api_import():
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name") or "bez nazvu")[:120]
        db.record_midi_import(conn, name, utcnow())
        return jsonify({"ok": True})

    @app.after_request
    def cache_headers(response):
        # HA's ingress is a proxy and the companion-app webview caches hard.
        # Without this an add-on update kept rendering the old CSS/JS until a
        # hard reload. HTML must not be stored at all; JS and CSS revalidate
        # through ETag (cheap 304) - and index.html also carries ?v=<version>.
        ctype = response.headers.get("Content-Type", "")
        if "text/html" in ctype:
            response.headers["Cache-Control"] = "no-store"
        elif "javascript" in ctype or "text/css" in ctype:
            response.headers["Cache-Control"] = "no-cache"
        return response

    return app


def build_plan(progress: dict) -> list[dict]:
    """Attach per-lesson progress and unlock state to the curriculum.

    Unlock rule: a lesson opens when the previous one in the module has at
    least 1 star; a module opens when the previous module is fully passed.
    Deliberately not XP-gated - that would stall a beginner behind grinding.
    """
    modules = []
    previous_module_passed = True

    for module in CURRICULUM["modules"]:
        lessons = []
        previous_lesson_passed = previous_module_passed

        for lesson in module["lessons"]:
            entry = dict(lesson)
            entry["progress"] = progress.get(lesson["id"], {
                "best_stars": 0, "best_accuracy": 0.0, "attempts": 0,
                "xp_total": 0, "completed_at": None,
            })
            entry["unlocked"] = previous_lesson_passed
            # This line is the whole unlock chain: without the reassignment on
            # failure every lesson after the first one was unlocked at once.
            previous_lesson_passed = entry["progress"]["best_stars"] >= 1
            lessons.append(entry)

        module_passed = all(l["progress"]["best_stars"] >= 1 for l in lessons)
        modules.append({
            "id": module["id"],
            "title": module["title"],
            "icon": module.get("icon"),
            "goal": module.get("goal"),
            "unlocked": previous_module_passed,
            "passed": module_passed,
            "lessons": lessons,
        })
        previous_module_passed = module_passed

    return modules


def app_version() -> str:
    path = "/app/VERSION"
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    return "dev"


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8100)), debug=True)
