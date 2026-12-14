# Changelog

## 0.1.2 — 2026-12-14

### Fixed
- Stale assets after an add-on update: the ingress/webview kept the old
  stylesheet, so the broken overlay stayed until a hard reload. Static links
  now carry ?v=<version> and responses send Cache-Control (html: no-store,
  css/js: no-cache with ETag revalidation).

## 0.1.1 — 2026-12-14

### Fixed
- The stats overlay (`.sheet`, display:grid in CSS) was visible from page load
  because the `hidden` attribute was overridden by the stylesheet rule, and it
  covered the whole screen - nothing on the page could be clicked. Added a
  global `[hidden] { display: none !important; }`.

## 0.1.0 — 2026-12-14

First working version.

### Added
- 9-module curriculum (30 lessons) with sequential unlocking.
- 10 Czech children's songs as JSON, fetched by `tools/fetch_songs.py`
  from ABC notation (repeat and volta expansion included).
- Gamification: XP (10/5/2 per attempt), stars (3★ needs ≥95 % and a clean
  final third), level `floor(sqrt(xp/50))+1`, daily streak, 3 hearts,
  16 badges. XP is the best run per lesson — replays cannot farm it.
- 6 sounds: sampled piano (FluidR3_GM, 12 samples), e-piano, bells, organ,
  strings, bass synth.
- Web MIDI input with auto-detect of the MiniLab; on-screen keyboard fallback.
- Function lessons for MiniLab features: tour, octave, transpose, tap tempo,
  arpeggiator (on/off, knobs, mode/division/swing, arp+chord+hold), chord
  mode, hold, pads A/B, beat, pads with keys, faders, knobs, touch strips,
  MIDI import.
- Flask + SQLite backend (source of truth for progress) as an HA add-on
  (ingress, port 8100, DB in `/data`).
- 163 tests.
