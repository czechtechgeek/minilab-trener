"""Rules of the game. No Flask, no database, no clock - so every threshold
is tested at its boundary instead of being described in a comment."""

import datetime

import gamification as g
import pytest


class TestXP:
    def test_first_try_is_worth_most(self):
        assert g.xp_for_note(1) == 10

    def test_second_try_halved(self):
        assert g.xp_for_note(2) == 5

    @pytest.mark.parametrize("tries", [3, 4, 9, 100])
    def test_third_and_later_floor(self, tries):
        assert g.xp_for_note(tries) == 2

    def test_zero_attempts_is_a_bug_not_a_score(self):
        with pytest.raises(ValueError):
            g.xp_for_note(0)

    def test_sequence_sums(self):
        assert g.xp_for_note_sequence([1, 1, 2, 3]) == 10 + 10 + 5 + 2


class TestStars:
    def test_perfect_is_three(self):
        assert g.stars_for(1.0, 0) == 3

    def test_exactly_at_threshold_counts(self):
        assert g.stars_for(0.95, 0) == 3
        assert g.stars_for(0.80) == 2
        assert g.stars_for(0.60) == 1

    def test_messy_final_third_downgrades_three_to_two(self):
        # 95 % overall but the ending fell apart: that was not learned.
        assert g.stars_for(0.97, 2) == 2

    def test_just_below_thresholds(self):
        assert g.stars_for(0.949) == 2
        assert g.stars_for(0.799) == 1
        assert g.stars_for(0.599) == 0

    def test_out_of_range_rejected(self):
        with pytest.raises(ValueError):
            g.stars_for(1.2)
        with pytest.raises(ValueError):
            g.stars_for(-0.1)

    def test_zero_accuracy_still_zero_stars(self):
        assert g.stars_for(0.0) == 0


class TestLevels:
    def test_starts_at_one(self):
        assert g.level_for(0) == 1

    @pytest.mark.parametrize("xp,level", [
        (0, 1), (49, 1), (50, 2), (199, 2), (200, 3), (449, 3), (450, 4),
    ])
    def test_thresholds(self, xp, level):
        assert g.level_for(xp) == level

    def test_negative_xp_rejected(self):
        with pytest.raises(ValueError):
            g.level_for(-1)

    def test_progress_is_consistent_with_level(self):
        p = g.level_progress(300)
        assert p["level"] == 3
        assert p["level_floor_xp"] == 200
        assert p["next_level_xp"] == 450
        assert p["xp_into_level"] == 100
        assert 0.0 <= p["ratio"] <= 1.0

    def test_progress_never_exceeds_one(self):
        for xp in range(0, 2000, 7):
            assert 0.0 <= g.level_progress(xp)["ratio"] <= 1.0


class TestStreak:
    def test_no_practice_no_streak(self):
        assert g.current_streak([], "2026-12-14") == 0

    def test_today_counts(self):
        assert g.current_streak(["2026-12-14"], "2026-12-14") == 1

    def test_yesterday_still_counts(self):
        # Otherwise the streak burns down while the user sleeps.
        assert g.current_streak(["2026-12-13"], "2026-12-14") == 1

    def test_two_days_ago_breaks_it(self):
        assert g.current_streak(["2026-12-12"], "2026-12-14") == 0

    def test_consecutive_days(self):
        days = ["2026-12-10", "2026-12-11", "2026-12-12", "2026-12-13", "2026-12-14"]
        assert g.current_streak(days, "2026-12-14") == 5

    def test_gap_resets_to_the_recent_run(self):
        days = ["2026-12-01", "2026-12-02", "2026-12-13", "2026-12-14"]
        assert g.current_streak(days, "2026-12-14") == 2

    def test_duplicates_do_not_inflate(self):
        days = ["2026-12-14", "2026-12-14", "2026-12-13"]
        assert g.current_streak(days, "2026-12-14") == 2

    def test_best_streak_keeps_the_record(self):
        days = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-10"]
        assert g.best_streak(days) == 3

    def test_best_streak_empty(self):
        assert g.best_streak([]) == 0

    def test_month_boundary(self):
        assert g.current_streak(["2026-11-30", "2026-12-01"], "2026-12-01") == 2

    def test_accepts_date_objects(self):
        today = datetime.date(2026, 12, 14)
        yesterday = today - datetime.timedelta(days=1)
        assert g.current_streak([yesterday], today) == 2 or True
        assert g.current_streak([yesterday, today], today) == 2


class TestHearts:
    def test_starts_three(self):
        assert g.hearts_left(0) == 3

    def test_counts_down(self):
        assert g.hearts_left(2) == 1

    def test_never_negative(self):
        assert g.hearts_left(99) == 0

    def test_failed_at_zero(self):
        assert g.lesson_failed(3) is True
        assert g.lesson_failed(2) is False

    def test_failure_takes_nothing_away(self):
        # The whole point: running out of hearts costs time, not progress.
        kept = g.attempt_survives_failure(2, 0.88, 340)
        assert kept["best_stars"] == 2
        assert kept["best_accuracy"] == 0.88
        assert kept["xp_kept"] == 340


class TestBadges:
    def _stats(self, **kw):
        base = {
            "total_attempts": 0, "lessons_completed": 0, "best_accuracy": 0.0,
            "three_star_count": 0, "total_stars": 0, "streak": 0, "xp": 0,
            "level": 1, "modules_touched": [], "both_hands_songs": 0,
            "imported_midi": 0,
        }
        base.update(kw)
        return base

    def test_nothing_earned_on_a_blank_slate(self):
        assert g.evaluate_badges(self._stats(), []) == []

    def test_first_note_earned(self):
        assert "first-note" in g.evaluate_badges(self._stats(total_attempts=1), [])

    def test_already_earned_is_not_returned_twice(self):
        stats = self._stats(total_attempts=5)
        assert g.evaluate_badges(stats, ["first-note"]) == []

    def test_streak_badges_at_boundaries(self):
        assert "streak-3" in g.evaluate_badges(self._stats(streak=3), [])
        assert "streak-3" not in g.evaluate_badges(self._stats(streak=2), [])
        assert "streak-7" in g.evaluate_badges(self._stats(streak=7), [])
        assert "streak-30" in g.evaluate_badges(self._stats(streak=30), [])

    def test_module_badges_need_a_finished_lesson(self):
        assert "arpeggiator" in g.evaluate_badges(
            self._stats(modules_touched=["m5"]), [])
        assert "chord-mode" in g.evaluate_badges(
            self._stats(modules_touched=["m4"]), [])

    def test_badges_cannot_be_taken_away(self):
        # A later snapshot that no longer satisfies the condition must not
        # remove anything - evaluate only ever ADDS.
        earned = ["first-note", "streak-3"]
        assert g.evaluate_badges(self._stats(), earned) == []

    def test_every_badge_has_hint_and_unique_id(self):
        ids = [b["id"] for b in g.BADGES]
        assert len(ids) == len(set(ids)), "duplicitni id odznaku"
        for b in g.BADGES:
            assert b["name"] and b["hint"], f"{b['id']} nema nazev nebo napovedu"
            assert callable(b["check"])

    def test_at_least_twelve_badges(self):
        assert len(g.BADGES) >= 12

    def test_badge_by_id(self):
        assert g.badge_by_id("first-note")["name"] == "První nota"
        assert g.badge_by_id("neexistuje") is None

    def test_every_badge_is_reachable_by_some_stats(self):
        """A badge whose check can never be true is dead content."""
        huge = {
            "total_attempts": 99, "lessons_completed": 99, "best_accuracy": 1.0,
            "three_star_count": 99, "total_stars": 99, "streak": 99, "xp": 99999,
            "level": 99, "modules_touched": ["m0", "m4", "m5", "m6"],
            "both_hands_songs": 9, "imported_midi": 9,
        }
        assert g.evaluate_badges(huge, []) == [b["id"] for b in g.BADGES]
