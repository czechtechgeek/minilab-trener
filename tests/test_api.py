"""HTTP and progress behaviour, against a real Flask test client.

The most important test in here is test_replay_does_not_farm_xp: without it,
grinding the easiest lesson would be the fastest way to level up, which turns
the whole thing into a chore instead of a trainer.
"""

import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

flask = pytest.importorskip("flask", reason="Flask neni nainstalovany")

import app as app_module  # noqa: E402


@pytest.fixture()
def client():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    application = app_module.create_app(path)
    application.config["TESTING"] = True
    with application.test_client() as c:
        yield c
    os.unlink(path)


def attempt(client, lesson_id="m0-l1", accuracy=1.0, mistakes=0,
            final_third=0, per_note=None, day="2026-12-14"):
    return client.post("/api/attempt", json={
        "lesson_id": lesson_id,
        "accuracy": accuracy,
        "mistakes": mistakes,
        "mistakes_final_third": final_third,
        "attempts_per_note": per_note if per_note is not None else [1, 1, 1, 1],
        "local_date": day,
    })


class TestStatic:
    def test_healthz(self, client):
        r = client.get("/healthz")
        assert r.status_code == 200
        assert r.get_json()["ok"] is True

    def test_index_is_served(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert b"MiniLab" in r.data

    def test_unknown_path_falls_back_to_the_app(self, client):
        # Client-side routes must not 404 in a single-page app.
        assert client.get("/neco/co/neexistuje").status_code == 200

    def test_assets_use_no_absolute_paths(self, client):
        """Ingress serves this under a prefix. An absolute /style.css would
        resolve outside the prefix and the page would come up unstyled."""
        html = client.get("/").get_data(as_text=True)
        assert 'href="/style.css"' not in html
        assert 'src="app.js' in html
        assert 'src="vendor/Tone.js' in html

    def test_assets_carry_a_version_to_bust_caches(self, client):
        # An add-on that updated while the ingress/webview kept the old CSS
        # was exactly the bug: the page loaded, the stale stylesheet hid
        # nothing, and the modal covered the screen.
        html = client.get("/").get_data(as_text=True)
        assert "style.css?v=" in html
        assert "app.js?v=" in html
        assert "vendor/Tone.js?v=" in html

    def test_html_is_not_stored_by_the_browser(self, client):
        r = client.get("/")
        assert "no-store" in r.headers.get("Cache-Control", "")

    def test_css_and_js_revalidate_via_etag(self, client):
        for path in ("/style.css", "/app.js"):
            r = client.get(path)
            assert "no-cache" in r.headers.get("Cache-Control", ""), path


class TestPlan:
    def test_plan_lists_modules(self, client):
        data = client.get("/api/plan").get_json()
        assert len(data["modules"]) == 9
        assert data["songs"]

    def test_every_module_has_at_least_three_lessons(self, client):
        for mod in client.get("/api/plan").get_json()["modules"]:
            assert len(mod["lessons"]) >= 3, mod["id"]

    def test_first_lesson_is_unlocked_and_rest_are_not(self, client):
        mods = client.get("/api/plan").get_json()["modules"]
        first = mods[0]
        assert first["lessons"][0]["unlocked"] is True
        assert first["lessons"][1]["unlocked"] is False
        assert mods[1]["unlocked"] is False

    def test_lesson_ids_are_unique(self, client):
        ids = [l["id"] for m in client.get("/api/plan").get_json()["modules"]
               for l in m["lessons"]]
        assert len(ids) == len(set(ids))

    def test_every_song_lesson_points_at_a_real_song(self, client):
        data = client.get("/api/plan").get_json()
        known = {s["id"] for s in data["songs"]}
        for mod in data["modules"]:
            for lesson in mod["lessons"]:
                if lesson.get("song_id"):
                    assert lesson["song_id"] in known

    def test_song_detail(self, client):
        r = client.get("/api/songs/skakal-pes")
        assert r.status_code == 200
        assert r.get_json()["notes"]

    def test_unknown_song_is_404(self, client):
        assert client.get("/api/songs/vymysl").status_code == 404


class TestAttempts:
    def test_perfect_run(self, client):
        r = attempt(client, per_note=[1, 1, 1, 1])
        assert r.status_code == 200
        body = r.get_json()
        assert body["stars"] == 3
        assert body["xp_this_run"] == 40       # 4 notes x 10
        assert body["stats"]["xp"] == 40
        assert body["stats"]["level"] == 1

    def test_second_try_scores_less(self, client):
        body = attempt(client, per_note=[1, 2, 3]).get_json()
        assert body["xp_this_run"] == 10 + 5 + 2

    def test_replay_does_not_farm_xp(self, client):
        first = attempt(client, per_note=[1, 1, 1, 1]).get_json()
        assert first["stats"]["xp"] == 40
        second = attempt(client, per_note=[1, 1, 1, 1]).get_json()
        assert second["outcome"]["xp_gained"] == 0
        assert second["stats"]["xp"] == 40, "XP se nesmi scitat z opakovani"

    def test_improvement_only_counts_the_difference(self, client):
        attempt(client, per_note=[1, 3, 3, 3]).get_json()   # 10+2+2+2 = 16
        better = attempt(client, per_note=[1, 1, 1, 1]).get_json()
        assert better["outcome"]["xp_gained"] == 24          # 40 - 16

    def test_worse_run_never_lowers_the_best(self, client):
        attempt(client, per_note=[1, 1, 1, 1])
        body = attempt(client, per_note=[1, 3, 3, 3]).get_json()
        assert body["stats"]["xp"] == 40
        # accuracy is recomputed server-side from the attempt counts:
        # (1.0 + 0.3 + 0.3 + 0.3) / 4 = 0.475 -> no stars. A client claiming
        # 100 % in the payload must not overwrite that.
        assert body["stars"] == 0

    def test_mistakes_in_the_final_third_cost_the_third_star(self, client):
        body = attempt(client, accuracy=1.0, final_third=2).get_json()
        assert body["stars"] == 2

    def test_running_out_of_hearts_gives_no_stars(self, client):
        body = attempt(client, accuracy=1.0, mistakes=3).get_json()
        assert body["stars"] == 0
        assert body["failed"] is True

    def test_failure_keeps_earned_xp(self, client):
        attempt(client, per_note=[1, 1, 1, 1])
        attempt(client, accuracy=0.4, mistakes=3, per_note=[1, 3, 3, 3])
        assert client.get("/api/stats").get_json()["stats"]["xp"] == 40

    def test_unlock_after_one_star(self, client):
        attempt(client)
        mods = client.get("/api/plan").get_json()["modules"]
        assert mods[0]["lessons"][1]["unlocked"] is True

    def test_first_badge_and_no_duplicate(self, client):
        first = attempt(client).get_json()
        assert any(b["id"] == "first-note" for b in first["new_badges"])
        second = attempt(client).get_json()
        assert not any(b["id"] == "first-note" for b in second["new_badges"])

    def test_three_stars_badge(self, client):
        body = attempt(client, per_note=[1, 1, 1, 1]).get_json()
        ids = [b["id"] for b in body["new_badges"]]
        assert "three-stars" in ids and "perfect" in ids

    def test_streak_counts_distinct_local_days(self, client):
        for day in ("2026-12-12", "2026-12-13", "2026-12-14"):
            attempt(client, lesson_id="m0-l1", day=day)
            client.post("/api/imports", json={"name": "x"})  # keeps requests separate
        stats = client.get("/api/stats?today=2026-12-14").get_json()["stats"]
        assert stats["streak"] == 3

    def test_streak_breaks_on_a_missed_day(self, client):
        for day in ("2026-12-01", "2026-12-14"):
            attempt(client, day=day)
            client.post("/api/imports", json={"name": "x"})
        stats = client.get("/api/stats?today=2026-12-14").get_json()["stats"]
        assert stats["streak"] == 1


class TestValidation:
    def test_unknown_lesson_is_rejected(self, client):
        assert attempt(client, lesson_id="neexistuje").status_code == 404

    def test_missing_fields_are_rejected(self, client):
        assert client.post("/api/attempt", json={}).status_code == 400

    def test_accuracy_out_of_range_is_rejected(self, client):
        assert attempt(client, accuracy=1.5).status_code == 400
        assert attempt(client, accuracy=-1).status_code == 400

    def test_bad_date_is_rejected(self, client):
        assert attempt(client, day="14.12.2026").status_code == 400

    def test_empty_body_is_rejected_not_crashed(self, client):
        r = client.post("/api/attempt", data="not json",
                        content_type="application/json")
        assert r.status_code == 400


class TestStats:
    def test_stats_start_empty_but_well_formed(self, client):
        data = client.get("/api/stats?today=2026-12-14").get_json()
        assert data["stats"]["xp"] == 0
        assert data["stats"]["level"] == 1
        assert data["stats"]["streak"] == 0
        assert data["level"]["xp_needed"] > 0
        assert len(data["all_badges"]) >= 12
        assert data["earned_badges"] == {}

    def test_settings_round_trip(self, client):
        assert client.post("/api/settings", json={"sound": "bells"}).status_code == 200
        assert client.get("/api/settings").get_json()["sound"] == "bells"

    def test_imports_are_counted(self, client):
        client.post("/api/imports", json={"name": "cover.mid"})
        stats = client.get("/api/stats?today=2026-12-14").get_json()["stats"]
        assert stats["imported_midi"] == 1


class TestPersistence:
    def test_progress_survives_a_new_connection(self, tmp_path):
        """The container gets recreated on every add-on update; the file in
        /data must be what carries the progress across."""
        db = str(tmp_path / "p.db")
        a = app_module.create_app(db)
        a.config["TESTING"] = True
        with a.test_client() as c:
            attempt(c)
        b = app_module.create_app(db)
        b.config["TESTING"] = True
        with b.test_client() as c:
            assert c.get("/api/stats").get_json()["stats"]["xp"] == 40

    def test_connection_works_from_another_thread(self, tmp_path):
        """gunicorn's gthread worker calls the handler on a pool thread, not
        the one that built the app. SQLite raises "objects created in a thread
        can only be used in that same thread" unless check_same_thread=False.
        Flask's test client itself is not thread-safe, so this tests the DB
        layer directly - the layer where the bug actually was.
        """
        import threading

        import db as db_module

        conn = db_module.connect(str(tmp_path / "t.db"))
        db_module.init(conn)
        result = {}

        def hit():
            try:
                result["rows"] = db_module.lesson_progress(conn)
            except Exception as exc:  # noqa: BLE001
                result["error"] = repr(exc)

        t = threading.Thread(target=hit)
        t.start()
        t.join(10)
        assert "error" not in result, result.get("error")
        assert result.get("rows") == {}
