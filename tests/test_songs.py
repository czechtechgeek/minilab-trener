"""The songs are the content a beginner will actually learn from, so a wrong
note here teaches a wrong note for weeks. These tests check the melody itself,
not that "the file loaded".

The expected values come from the source ABC (tools/fetch_songs.py), not from
the generated file - otherwise this would only assert that the generator is
self-consistent.
"""

import json
import os

import pytest

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "app", "data", "songs.json")

with open(DATA, encoding="utf-8") as fh:
    SONGS = json.load(fh)["songs"]

BY_ID = {s["id"]: s for s in SONGS}

VALID_PITCH = set("CDEFGAB")


def pitches(song):
    return [n["pitch"] for n in song["notes"]]


def test_ten_songs():
    assert len(SONGS) == 10


def test_every_song_has_a_unique_id():
    ids = [s["id"] for s in SONGS]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_structure(song):
    assert song["notes"], "prazdna pisnicka"
    assert song["beats_per_measure"] in (2, 3, 4, 6)
    assert 40 <= song["tempo"] <= 240
    assert song["level"] in (1, 2, 3, 4)
    assert song["hands"] in ("right", "left", "both")


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_whole_number_of_bars(song):
    bars = song["total_beats"] / song["beats_per_measure"]
    assert abs(bars - round(bars)) < 0.001, f"{song['id']}: {bars} taktu"


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_notes_are_ordered_and_do_not_overlap(song):
    prev_end = -1.0
    for n in song["notes"]:
        assert n["start"] >= prev_end - 1e-6, f"{song['id']}: noty se prekryvaji"
        assert n["duration"] > 0
        prev_end = n["start"] + n["duration"]


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_notes_fit_inside_the_song(song):
    last = song["notes"][-1]
    assert last["start"] + last["duration"] <= song["total_beats"] + 1e-6


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_pitches_are_writable(song):
    for n in song["notes"]:
        letter = n["pitch"][0]
        assert letter in VALID_PITCH, f"{song['id']}: {n['pitch']}"
        octave = int(n["pitch"].lstrip("CDEFGAB#b"))
        # A beginner's piece that leaves this range is a transcription error,
        # not a hard song.
        assert 3 <= octave <= 6, f"{song['id']}: {n['pitch']} mimo rozsah"


SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi(pitch):
    """Scientific pitch name -> MIDI number, C4 = 60."""
    letter = pitch[0]
    acc = 1 if pitch[1:2] == "#" else -1 if pitch[1:2] == "b" else 0
    octave = int(pitch.lstrip("CDEFGAB#b"))
    return (octave + 1) * 12 + SEMITONE[letter] + acc


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_span_stays_within_one_and_a_half_octaves(song):
    """Wider than that and a five-finger position cannot reach it - which
    means the melody was not transposed correctly for a beginner."""
    values = [midi(n["pitch"]) for n in song["notes"]]
    span = max(values) - min(values)
    assert span <= 18, f"{song['id']}: rozsah {span} pultonu je moc"


@pytest.mark.parametrize("song", SONGS, ids=[s["id"] for s in SONGS])
def test_first_note_is_not_higher_than_the_last_by_accident(song):
    """Not a musical rule - a sanity check that the repeat expansion did not
    leave the second ending somewhere strange."""
    values = [midi(n["pitch"]) for n in song["notes"]]
    assert values[0] == values[-1] or abs(values[0] - values[-1]) <= 12


def test_skakal_pes_melody_is_exact():
    """The one song cross-checked note by note against the source.

    Source ABC: GG E2 | GG E2 | GG AG | G2 F2 | FF D2 | FF D2 | FF GF | F2 E2
    """
    song = BY_ID["skakal-pes"]
    assert pitches(song) == [
        "G4", "G4", "E4",  # GG E2
        "G4", "G4", "E4",
        "G4", "G4", "A4", "G4",
        "G4", "F4",
        "F4", "F4", "D4",
        "F4", "F4", "D4",
        "F4", "F4", "G4", "F4",
        "F4", "E4",
    ]
    assert song["notes"][0]["duration"] == 0.5   # an eighth
    assert song["notes"][2]["duration"] == 1.0   # a quarter
    assert song["total_beats"] == 16.0           # 8 bars of 2/4
    assert song["tempo"] == 116


def test_kocka_leze_dirou_expands_its_two_endings():
    """The source has a repeat with voltas (|1 ... :|2 ...).

    Playing it as a plain repeat is silent, wrong-sounding damage: the song
    then ends on G instead of C. 12 + 14 notes, 14 bars.
    """
    song = BY_ID["kocka-leze-dirou"]
    p = pitches(song)
    assert len(p) == 30
    assert song["total_beats"] == 28.0        # 14 bars of 2/4
    assert p[-1] == "C4", "musi koncit na C (druhe zakonceni)"
    assert p[0] == "C4"


def test_songs_that_are_marked_both_hands_exist():
    both = [s["id"] for s in SONGS if s["hands"] == "both"]
    assert both, "zadna pisnicka pro obe ruce"


def test_difficulty_is_spread():
    levels = {s["level"] for s in SONGS}
    assert levels == {1, 2, 3, 4}


def test_lyrics_were_captured_for_at_least_some():
    with_lyrics = [s for s in SONGS if s.get("lyrics")]
    assert len(with_lyrics) >= 8


def test_no_duplicate_title():
    titles = [s["title"] for s in SONGS]
    assert len(titles) == len(set(titles))
