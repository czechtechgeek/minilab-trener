# MiniLab trenér

Gamifikovaná výuka hry na klávesy pro **Arturia MiniLab 3** — dětské písničky,
rytmus, akordy a všechny funkce kontroleru (arpeggiator, Chord Mode, pady,
fadery). Běží jako add-on v Home Assistantu, nebo samostatně.

Všechno je offline: zvuk i MIDI jsou v prohlížeči, server drží jen plán a postup.

## Co to umí

- **9 modulů, 30 lekcí** — od „kde je C" po celé písničky oběma rukama.
  Lekce se odemykají po dokončení předchozí (1★ stačí), moduly po dokončení
  předchozího modulu. Žádné zamykání za XP.
- **10 dětských písniček** v C dur / G dur / F dur, v JSONu (nota, začátek,
  délka), s prstokladem jako čísly a se slabikami pod notami.
- **Gamifikace** — XP (10/5/2 podle pokusu), hvězdy (3★ = 95 % a čistá
  poslední třetina), level `floor(sqrt(xp/50))+1`, série dní, 3 srdce,
  16 odznaků.
- **6 zvuků** — klavír (skutečné samply), elektrické piano, zvonkohra, varhany,
  smyčce, baskytara.
- **Web MIDI** — MiniLab se připojí sám (class-compliant, nic se neinstaluje).
- **Obrazovková klávesnice** — bez připojeného MiniLabu se dá hrát myší nebo
  prstem (tablet, mobil).
- **9 funkcí MiniLabu** v digitálním textu i v cvičení: prohlídka, octáva,
  transpozice, tap tempo, arp on/off, 8 knobů, mode/division/swing, arp +
  chord + hold, chord mode, hold, pady A/B, beat, pady při hraní, fadery,
  knoby, dotykové pásky, import MIDI.
- **Wait režim** je výchozí: appka stojí a čeká na správnou notu. Metronom se
  zapíná tlačítkem.

## Požadavky

- **Prohlížeč s Web MIDI: Chrome, Edge nebo Opera. Firefox ne.**
  (Bez Web MIDI appka funguje, jen hraješ myší/dotykem.)
- MiniLab 3 zapojený přes USB. Nic se neinstaluje — je class-compliant.
- Pro add-on: Home Assistant na Raspberry Pi (aarch64) nebo kdekoliv jinde.

## Nasazení

### A) Jako lokální Home Assistant add-on

**HA neumí klonovat privátní repo** — token v URL nepodporuje. Proto se add-on
instaluje lokálně nakopírováním:

1. Zkopíruj obsah adresáře **`addon/`** (ne kořen repa!) na HA hosta do
   `/addons/minilab-trener/`.
2. HA → **Nastavení → Doplňky → Obchod → ⋮ → Zkontrolovat aktualizace**.
3. Nainstaluj **MiniLab trenér**. Otevře se v postranním panelu (ingress).

Po každém commitu:

```bash
./packaging/sync_addon.sh          # app/ -> addon/src/, kontrola portu
# a zvyš "version" v addon/config.yaml — jinak HA nabídne aktualizaci,
# která nic neaktualizuje
```

Port add-onu je **8100** (`ingress_port` v `config.yaml`, `EXPOSE` v Dockerfile,
`PORT` v `run.sh` — sync skript hlídá, že se nerozešly).

Postup se ukládá do SQLite v `/data/minilab.db` (volume `/data`), takže přežije
aktualizaci add-onu i vymazání dat prohlížeče.

### B) Ruční spuštění (vývoj)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python3 app/app.py            # http://127.0.0.1:8100  (APP_DB=... PORT=...)
# nebo produkčně:
APP_DB=/tmp/ml.db PORT=8100 gunicorn --chdir app --workers 1 --threads 4 app:app
```

`APP_DB` je cesta k SQLite souboru (default `minilab.db` v aktuálním adresáři).
`PORT` default 8100.

### Ingress past

HA servíruje appku pod `/api/hassio_ingress/<token>/` — a ta cesta sama začíná
`/api/`. Naivní přepis prefixu ho dá dvakrát. Proto:

- HTML používá jen **relativní cesty** (`style.css`, `app.js`, `vendor/Tone.js`).
- `app/static/app.js` si základ API spočítá z `location.pathname` — funguje
  pod ingressem, na přímém portu i z `file://`.

## Testy

```bash
pip install -r requirements.txt pytest
python3 -m pytest tests/ -q          # 163 testů
```

Co pokrývají: pravidla XP/hvězdy/level/streak (thresholdy na hraně), strukturu
a melodie písniček (Skákal pes notu po notě proti zdroji; Kočka leze dírou
s rozvinutými voltami), HTTP API (odemykání, odznaky, validace, opakování
nefarmí XP), persistenti přes nové spojení a volání DB z jiného vlákna
(gunicorn gthread — tuhle chybu test-client nechytí).

### Zdroje dat

Písničky se neopisují ručně. `tools/fetch_songs.py` stáhne ABC zápisy
z noticky.net (vysázené v LilyPondu, ověřené redakcí), převede je na JSON
a rozvine repetice a volty (`|: ... :|`, `|1 ... :|2 ...`). Bez rozvinutí volt
by píseň skončila špatnou notou — a nikdo by si toho nevšiml.

```bash
python3 tools/fetch_songs.py        # -> app/data/songs.json
python3 tools/fetch_songs.py -v     # + vypíše melodie
```

Zdrojem jsou lidové písničky v public domain; v repu je jen osekaná melodická
linka (nota, začátek, délka), ne zdrojové soubory.

Sousady (dark) v `app/static/vendor/VERSIONS.md`.

## Struktura

```
app/
  app.py            Flask app, API, odemykání plánu
  db.py             SQLite schema + helpers (WAL, lock na transakce)
  gamification.py   čisté funkce: XP, hvězdy, level, streak, odznaky
  data/             curriculum.json (9 modulů), songs.json (10 písniček)
  static/           index.html, app.js, style.css, samples/, vendor/
addon/              HA add-on: config.yaml, Dockerfile, run.sh, src/ (gener.)
packaging/          sync_addon.sh
tools/              fetch_songs.py, make_icons.py
tests/              test_gamification.py, test_songs.py, test_api.py
```

## Verze

- Tag `vX.Y.Z` + záznam v `CHANGELOG.md` **před** tagem.
- `version` v `addon/config.yaml` a `CHANGELOG.md` musí souhlasit.

## Co ještě není

- Import vlastního `.mid` — formulář uloží `midi_imports` záznam (počítá se
  do odznaku), ale samotné přehrání MIDI v prohlížeči není.
- Notová osnova (ABCjs) — v UI není, je jen piano-roll s názvy not.
- Slabiky z `lyrics` se načtou do dat, ale v piano-rollu se nezobrazují.
- Mobil: layout se přizpůsobí, ale dotykový klavír je testovaný jen na desktop
  prohlížeči.

## Licence

MIT — viz `LICENSE`. Zvukové samply klavíru: **FluidR3_GM** (MIT).
Tone.js: MIT.
