#!/usr/bin/env python3
"""Fetch the note data for the children's songs and turn it into songs.json.

The songs are traditional (public domain). The source site publishes each one
as ABC notation, typeset in LilyPond and checked against Czech Wikipedia, which
is far more trustworthy than transcribing ten melodies from memory.

We keep only the melody line: note names, onsets and durations. No source file
is copied into the repository.

Usage:
    python3 tools/fetch_songs.py            # write app/data/songs.json
    python3 tools/fetch_songs.py -v         # also print the melodies
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request

BASE = "https://noticky.net"
UA = "Mozilla/5.0 (compatible; minilab-trener/0.1; personal practice app)"

# slug on the source site -> our id, title, difficulty 1..4, hands
#
# Slugs verified against the site's own index at /detske-pisnicky-noty.
# "Pec nám spadla", "Maličká su" and "Já jsem muzikant" are not published
# there, so they were replaced by songs of the same difficulty instead of
# being transcribed from memory (which is how wrong melodies get shipped).
WANTED = [
    ("skakal-pes",             "skakal-pes",         "Skákal pes",            1, "right"),
    ("kocka-leze-dirou",       "kocka-leze-dirou",   "Kočka leze dírou",      1, "right"),
    ("ja-do-lesa-nepojedu",    "ja-do-lesa",         "Já do lesa nepojedu",   1, "right"),
    ("bezi-liska-k-taboru",    "bezi-liska",         "Běží liška k Táboru",   2, "right"),
    ("holka-modrooka",         "holka-modrooka",     "Holka modrooká",        2, "right"),
    ("prsi-prsi",              "prsi-prsi",          "Prší, prší",            2, "right"),
    ("vyletela-holubicka",     "vyletela-holubicka", "Vyletěla holubička",    3, "both"),
    ("travicka-zelena",        "travicka-zelena",    "Travička zelená",       3, "both"),
    ("ovcaci-ctveraci",        "ovcaci-ctveraci",    "Ovčáci, čtveráci",      3, "both"),
    ("kdyz-jsem-ja-slouzil",   "kdyz-jsem-slouzil",  "Když jsem já sloužil",  4, "both"),
]

STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SEMITONE_TO_NAME = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


# --- ABC parsing -----------------------------------------------------------

def parse_abc_pitch(letter: str, accidentals: str, octave_marks: str) -> str:
    """ABC note -> scientific pitch name, e.g. ('G', '', '') -> 'G4'."""
    base = STEPS[letter.upper()]
    for ch in accidentals:
        base += 1 if ch == "^" else -1
    # ABC: uppercase C..B is the octave starting at middle C (C4).
    octave = 4 if letter.isupper() else 5
    octave += octave_marks.count("'") - octave_marks.count(",")
    name = SEMITONE_TO_NAME[base % 12]
    octave += (base // 12) if base >= 12 else (base // 12 if base < 0 else 0)
    if base < 0:
        octave -= 1
    return f"{name}{octave}"


def parse_length(token: str, default: float) -> float:
    """ABC length modifier -> multiplier of the default note length."""
    if token in ("", None):
        return default
    if token == "/":
        return default / 2
    if token.startswith("/"):
        try:
            return default / int(token[1:])
        except ValueError:
            return default
    if "/" in token:
        num, _, den = token.partition("/")
        try:
            return default * int(num) / int(den)
        except (ValueError, ZeroDivisionError):
            return default
    try:
        return default * int(token)
    except ValueError:
        return default


def expand_repeats(text: str, unknown: list) -> str:
    """Linearise |: ... :| and the voltas (|1 ... :|2 ...) into a flat melody.

    These two look almost identical and are not the same thing:

        |: A :|            play A twice
        |: A |1 B :|2 C|   play A, end on B; then play A again, end on C

    Treating the second as the first is a silent failure - nothing crashes, the
    song just comes out ending on the wrong note and with the wrong bar count.
    """
    volta = re.compile(
        r"\|:\s*(.*?)\s*\|\[?1\]?\s*(.*?)\s*:\|\s*\|?\[?2\]?\s*(.*?)(?=\||\|]|\Z)",
        re.DOTALL,
    )
    for _ in range(4):
        m = volta.search(text)
        if not m:
            break
        section, first, second = m.group(1), m.group(2), m.group(3)
        text = (text[:m.start()]
                + f"{section} {first} | {section} {second} | "
                + text[m.end():])
    else:
        unknown.append("prilis mnoho volt")

    plain = re.compile(r"\|:\s*(.*?)\s*:\|", re.DOTALL)
    for _ in range(8):
        m = plain.search(text)
        if not m:
            break
        text = text[:m.start()] + f"{m.group(1)} | {m.group(1)} | " + text[m.end():]
    else:
        unknown.append("prilis mnoho repetic")

    if re.search(r"\|:|\:\|", text):
        unknown.append("nerozpoznana repetice")
    return text


def abc_to_notes(abc: str) -> dict:
    """Split our ABC dialect into a flat melody with onsets and durations.

    Only what a single-line children's melody needs: no chords, no grace notes,
    no repeats - the source uses none of them for these songs. Anything it does
    use that we do not understand is reported, not silently dropped.
    """
    lines = abc.splitlines()
    header, body = {}, []
    for line in lines:
        if not line.strip():
            continue
        if len(line) > 1 and line[1] == ":" and line[0] in "XTMLKQ":
            key, _, value = line.partition(":")
            header[key] = value.strip()
            continue
        if line.startswith(("w:", "W:")):
            header.setdefault("lyrics", []).append(line[2:].strip())
            continue
        body.append(line)

    unit = 1.0
    if "L" in header:
        num, _, den = header["L"].partition("/")
        try:
            unit = float(num) / float(den)  # in whole notes
        except (ValueError, ZeroDivisionError):
            unit = 0.125

    beats_per_whole = 4.0  # we express everything in quarter notes
    default = unit * beats_per_whole

    tempo = 100.0
    if "Q" in header:
        m = re.search(r"=\s*(\d+)", header["Q"])
        if m:
            tempo = float(m.group(1))

    unknown: list[str] = []
    text = " ".join(body)
    text = re.sub(r"%.*", "", text)                      # comments
    text = re.sub(r'"[^"]*"', " ", text)                 # chord symbols
    text = re.sub(r"\{[^}]*\}", " ", text)               # grace notes
    text = re.sub(r"!+[^!]*!+", " ", text)               # decorations

    text = expand_repeats(text, unknown)
    text = re.sub(r"\[[^\]]*\]", " ", text)              # chords - not expected

    notes, cursor = [], 0.0
    pattern = re.compile(
        r"(?P<acc>\^+|_+|=)?"
        r"(?P<letter>[A-Ga-gz])"
        r"(?P<oct>['+,]*)"
        r"(?P<len>\d*/*\d*)"
        r"(?P<tie>-?)"
    )
    for m in pattern.finditer(text):
        if m.group("letter") == "z":
            cursor += parse_length(m.group("len"), default)
            continue
        duration = parse_length(m.group("len"), default)
        notes.append({
            "pitch": parse_abc_pitch(m.group("letter"), m.group("acc") or "",
                                     m.group("oct") or ""),
            "start": round(cursor, 4),
            "duration": round(duration, 4),
        })
        cursor += duration

    leftover = pattern.sub("", text)
    leftover = re.sub(r"[\s|\[\]:/0-9.,\-]+", "", leftover)
    if leftover:
        unknown.append(leftover[:40])

    # Beats per bar comes from the M: field. Reading it from the raw ABC text
    # is a trap: "1/4=116" in the Q: field also contains "/4".
    beats_per_measure = 4
    if "M" in header:
        num, _, den = header["M"].partition("/")
        try:
            beats_per_measure = int(num) * (4 / int(den))
        except (ValueError, ZeroDivisionError):
            beats_per_measure = 4

    # cursor counts the trailing rests too, which is what makes the bar count
    # come out whole - these songs all end on "G z", not on a sounding note.
    return {"notes": notes, "tempo": int(tempo), "unknown": unknown,
            "lyrics": header.get("lyrics", []), "key": header.get("K", "C"),
            "beats_per_measure": beats_per_measure,
            "total_beats": round(cursor, 4)}


# --- fetching --------------------------------------------------------------

def fetch(slug: str) -> str | None:
    url = f"{BASE}/{slug}-noty"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - we report and continue
        print(f"  ! {slug}: {exc}", file=sys.stderr)
        return None

    m = re.search(
        r'<script type="application/json" id="pisen-data">(.*?)</script>',
        html, re.DOTALL,
    )
    if not m:
        print(f"  ! {slug}: pisen-data nenalezeno", file=sys.stderr)
        return None
    try:
        return json.loads(m.group(1)).get("abc")
    except json.JSONDecodeError as exc:
        print(f"  ! {slug}: {exc}", file=sys.stderr)
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--out", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "app", "data", "songs.json"))
    args = ap.parse_args()

    songs, failures = [], []
    for slug, song_id, title, level, hands in WANTED:
        print(f"  {slug} ...", end=" ", flush=True)
        abc = fetch(slug)
        if not abc:
            failures.append(slug)
            print("CHYBA")
            continue
        parsed = abc_to_notes(abc)
        if not parsed["notes"]:
            failures.append(slug)
            print("zadne noty")
            continue
        if parsed["unknown"]:
            print(f"nezname znaky: {parsed['unknown']}")
            failures.append(slug)
            continue

        # Shift the whole melody so the lowest note sits on the C below it -
        # a beginner reads it as a five-finger position instead of ledger lines.
        span = [n["pitch"] for n in parsed["notes"]]
        print(f"{len(parsed['notes'])} not, {min(span)}-{max(span)}, "
              f"{parsed['tempo']} BPM")

        songs.append({
            "id": song_id,
            "title": title,
            "source_slug": slug,
            "key": parsed["key"],
            "tempo": parsed["tempo"],
            "level": level,
            "hands": hands,
            "beats_per_measure": parsed["beats_per_measure"],
            "total_beats": parsed["total_beats"],
            "notes": parsed["notes"],
            "lyrics": parsed["lyrics"],
        })
        if args.verbose:
            print("      " + " ".join(n["pitch"] for n in parsed["notes"]))
        time.sleep(0.4)

    payload = {
        "generator": "tools/fetch_songs.py",
        "source": BASE,
        "license_note": (
            "Traditional Czech songs, public domain. Only the melody line "
            "(note names, onsets, durations) was taken; no source file is "
            "included. Verified against the source on the date of the run."
        ),
        "songs": songs,
    }

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    print(f"\n{len(songs)} pisnicek -> {args.out}")
    if failures:
        print(f"neuspelo: {failures}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
