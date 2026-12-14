/* MiniLab trenér — frontend.
 *
 * Sound and MIDI live here in the browser, not on the server: any network hop
 * between a key press and a note makes this unusable. The server holds the
 * plan, the progress and the stats.
 *
 * Ingress: Home Assistant serves this under /api/hassio_ingress/<token>/, and
 * that path already starts with /api/. A naive rewrite doubles the prefix, so
 * the API base is computed from location.pathname instead - works identically
 * under ingress, on a direct port and on file://.
 */

'use strict';

/* ------------------------------------------------------------------ api -- */

const ING = (location.pathname.match(/^\/api\/hassio_ingress\/[^/]+/) || [''])[0];
const API = ING + '/api';

const Api = {
  async get(path) {
    const r = await fetch(API + path, { cache: 'no-store' });
    if (!r.ok) throw new Error(path + ' -> ' + r.status);
    return r.json();
  },
  async post(path, body) {
    const r = await fetch(API + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!r.ok) throw new Error(path + ' -> ' + r.status);
    return r.json();
  },
};

/* ----------------------------------------------------------- note names -- */

const SHARP = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const PC = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const NOTE_RE = /^([A-G])(#|b)?(-?\d)$/;

function noteToMidi(name) {
  const m = NOTE_RE.exec(String(name).trim());
  if (!m) return null;
  let pc = PC[m[1]];
  if (m[2] === '#') pc += 1;
  if (m[2] === 'b') pc -= 1;
  // MIDI 60 is C4; octave -1 starts at 0.
  return (parseInt(m[3], 10) + 1) * 12 + pc;
}

function midiToNote(midi) {
  return SHARP[((midi % 12) + 12) % 12] + (Math.floor(midi / 12) - 1);
}

function isBlack(midi) {
  return SHARP[((midi % 12) + 12) % 12].includes('#');
}

/* -------------------------------------------------------------- sound ---- */

const SAMPLE_FILES = {
  C3: 'C3.mp3', 'D#3': 'Eb3.mp3', 'F#3': 'Gb3.mp3', A3: 'A3.mp3',
  C4: 'C4.mp3', 'D#4': 'Eb4.mp3', 'F#4': 'Gb4.mp3', A4: 'A4.mp3',
  C5: 'C5.mp3', 'D#5': 'Eb5.mp3', 'F#5': 'Gb5.mp3', A5: 'A5.mp3',
};

// Each voice is deliberately distinct: a beginner needs to HEAR that they
// changed something, otherwise the sound switch is a hidden setting.
const VOICES = [
  { id: 'piano', label: 'Klavír', sampler: true },
  {
    id: 'epiano', label: 'El. piano',
    make: () => new Tone.PolySynth(Tone.FMSynth, {
      harmonicity: 3, modulationIndex: 8,
      envelope: { attack: 0.002, decay: 1.4, sustain: 0.18, release: 1.2 },
    }),
  },
  {
    id: 'bells', label: 'Zvonkohra',
    make: () => new Tone.PolySynth(Tone.FMSynth, {
      harmonicity: 5.5, modulationIndex: 14,
      envelope: { attack: 0.001, decay: 2.2, sustain: 0.02, release: 2.5 },
    }),
  },
  {
    id: 'organ', label: 'Varhany',
    make: () => new Tone.PolySynth(Tone.Synth, {
      oscillator: { type: 'fatsawtooth', count: 3, spread: 18 },
      envelope: { attack: 0.05, decay: 0.1, sustain: 0.9, release: 0.4 },
    }),
  },
  {
    id: 'strings', label: 'Smyčce',
    make: () => new Tone.PolySynth(Tone.Synth, {
      oscillator: { type: 'sawtooth' },
      envelope: { attack: 0.35, decay: 0.3, sustain: 0.75, release: 0.9 },
      filter: { type: 'lowpass', frequency: 1800 },
      filterEnvelope: { attack: 0.4, decay: 0.2, sustain: 0.6, release: 1 },
    }),
  },
  { id: 'bass', label: 'Baskytara', mono: true },
];

const Sound = {
  ready: false,
  voice: null,
  voiceId: localStorage.getItem('sound') || 'piano',
  sampler: null,
  mono: null,

  async init() {
    if (this.ready) return;
    await Tone.start();
    Tone.getDestination().volume.value = -6;

    // Long release so notes do not click when a lesson stops mid-phrase.
    for (const v of VOICES) {
      if (v.make) v.node = v.make();
    }
    this.ready = true;
    this.select(this.voiceId);
  },

  select(id) {
    const v = VOICES.find((x) => x.id === id) || VOICES[0];
    this.voiceId = v.id;
    localStorage.setItem('sound', v.id);
    const btn = document.getElementById('btn-sound');
    if (btn) btn.textContent = v.label;
  },

  cycle() {
    const i = VOICES.findIndex((v) => v.id === this.voiceId);
    this.select(VOICES[(i + 1) % VOICES.length].id);
    this.note([60], 0.35);
  },

  /** Lazily build the piano sampler - it is 12 requests, no point before a key. */
  async ensureSampler() {
    if (this.sampler) return this.sampler;
    const urls = {};
    for (const [note, file] of Object.entries(SAMPLE_FILES)) urls[note] = file;
    this.sampler = new Tone.Sampler({
      urls,
      baseUrl: 'samples/',
      release: 1.2,
    }).toDestination();
    await Tone.loaded();
    return this.sampler;
  },

  async note(notes, seconds = 0.9) {
    if (!this.ready) return;
    if (this.voiceId === 'piano') {
      await this.ensureSampler();
      this.sampler.triggerAttackRelease(notes, seconds);
      return;
    }
    if (this.voiceId === 'bass') {
      if (!this.mono) {
        this.mono = new Tone.MonoSynth({
          oscillator: { type: 'square' },
          envelope: { attack: 0.01, decay: 0.25, sustain: 0.4, release: 0.4 },
          filterEnvelope: { attack: 0.01, decay: 0.2, sustain: 0.3, baseFrequency: 90, octaves: 2.4 },
        }).toDestination();
      }
      for (const n of notes) this.mono.triggerAttackRelease(n, seconds);
      return;
    }
    const v = VOICES.find((x) => x.id === this.voiceId);
    v.node.triggerAttackRelease(notes, seconds);
  },
};

/* ---------------------------------------------------------------- midi --- */

const Midi = {
  ready: false,
  inputs: [],
  activeId: null,
  subscribers: [],

  onNote(fn) { this.subscribers.push(fn); },

  emit(midi, velocity) {
    for (const fn of this.subscribers) fn(midi, velocity);
  },

  async init() {
    const btn = document.getElementById('btn-midi');
    if (!navigator.requestMIDIAccess) {
      btn.textContent = 'Klávesy: prohlížeč nepodporuje MIDI';
      btn.classList.add('warn');
      btn.title = 'Web MIDI umí Chrome a Edge. Firefox ne.';
      return;
    }
    try {
      const access = await navigator.requestMIDIAccess({ sysex: false });
      this.access = access;
      access.onstatechange = () => this.refresh();
      this.refresh();
    } catch (err) {
      btn.textContent = 'Klávesy: přístup zamítnut';
      btn.classList.add('warn');
      btn.title = String(err);
    }
  },

  refresh() {
    this.inputs = [...this.access.inputs.values()];
    const btn = document.getElementById('btn-midi');

    // Only ask the user to choose when there is a real choice to make.
    let chosen = this.inputs.find((i) => /minilab|arturia/i.test(i.name));
    if (!chosen && this.inputs.length === 1) chosen = this.inputs[0];
    if (!chosen && this.inputs.length > 1) {
      chosen = this.inputs.find((i) => i.id === this.activeId) || null;
    }

    for (const i of this.inputs) i.onmidimessage = (e) => this.handle(e);

    if (chosen) {
      this.activeId = chosen.id;
      btn.textContent = 'Klávesy: ' + chosen.name.slice(0, 22);
      btn.classList.add('ok');
      btn.classList.remove('warn');
      btn.title = 'Připojeno. Kliknutím vybereš jiný vstup.';
    } else if (this.inputs.length > 1) {
      btn.textContent = 'Klávesy: vyber (' + this.inputs.length + ')';
      btn.classList.add('warn');
      btn.title = this.inputs.map((i) => i.name).join('\n');
    } else {
      btn.textContent = 'Klávesy: nepřipojeno';
      btn.classList.add('warn');
      btn.classList.remove('ok');
      btn.title = 'Zapoj MiniLab přes USB. Zatím můžeš hrát myší na klávesnici dole.';
    }
    UI.renderPlan();
  },

  handle(e) {
    const [status, d1, d2] = e.data;
    const kind = status & 0xf0;
    if (kind === 0x90 && d2 > 0) {
      Keyboard.light(d1, true);
      if (this.activeId && e.target && e.target.id !== this.activeId
          && this.inputs.length > 1) return;
      this.emit(d1, d2 / 127);
    } else if (kind === 0x80 || (kind === 0x90 && d2 === 0)) {
      Keyboard.light(d1, false);
    }
    // CC and aftertouch are deliberately ignored: this app scores notes and
    // never pretends to read the MiniLab's own arpeggiator state.
  },
};

/* -------------------------------------------------------------- rolling -- */

const Roll = {
  notes: [],
  pos: 0,
  hits: [],
  pxPerBeat: 70,
  canvas: null,
  ctx: null,

  init() {
    this.canvas = document.getElementById('roll');
    this.ctx = this.canvas.getContext('2d');
    const ro = new ResizeObserver(() => this.resize());
    ro.observe(this.canvas);
    this.resize();
    const loop = () => { this.draw(); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  },

  resize() {
    const r = this.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.max(1, Math.round(r.width * dpr));
    this.canvas.height = Math.max(1, Math.round(r.height * dpr));
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.w = r.width;
    this.h = r.height;
  },

  setNotes(events, startBeat) {
    this.notes = events;
    this.pos = startBeat || 0;
  },

  hitLine() { return this.h - 46; },

  draw() {
    if (!this.ctx) return;
    const { ctx, w, h } = this;
    ctx.clearRect(0, 0, w, h);
    if (!this.notes.length) return;

    const line = this.hitLine();
    const pitches = this.notes.flatMap((n) => n.midis);
    const lo = Math.min(...pitches) - 2;
    const hi = Math.max(...pitches) + 2;
    const rowH = Math.max(4, Math.min(22, line / Math.max(1, hi - lo + 1)));
    const x0 = 26;

    const xOf = (midi) => x0 + (midi - lo) * ((w - x0 - 10) / Math.max(1, hi - lo + 1));

    // guide lines every octave
    ctx.strokeStyle = '#1d2650';
    ctx.lineWidth = 1;
    for (let m = lo; m <= hi; m++) {
      if (m % 12 !== 0) continue;
      ctx.beginPath();
      ctx.moveTo(xOf(m), 0);
      ctx.lineTo(xOf(m), line);
      ctx.stroke();
    }

    for (let i = 0; i < this.notes.length; i++) {
      const n = this.notes[i];
      const y = line - (n.start - this.pos) * this.pxPerBeat;
      const height = n.duration * this.pxPerBeat;
      if (y + height < -40) break;
      if (y > h + 40) continue;

      const done = i < this.cursor;
      const current = i === this.cursor;
      for (const m of n.midis) {
        ctx.fillStyle = done ? '#2f3a6b'
          : current ? '#ffc759'
            : isBlack(m) ? '#5c6bb0' : '#8ea2e8';
        ctx.fillRect(xOf(m) + 1, y, Math.max(4, xOf(m + 1) - xOf(m) - 2), Math.max(3, height - 2));
      }
    }

    // hit line + label band
    ctx.fillStyle = 'rgba(255,199,89,.10)';
    ctx.fillRect(0, line - 3, w, 6);
    ctx.fillStyle = '#ffc759';
    ctx.fillRect(0, line - 1, w, 2);

    ctx.fillStyle = '#9aa4cc';
    ctx.font = '11px system-ui, sans-serif';
    for (let m = lo; m <= hi; m++) {
      if (m % 12 !== 0) continue;
      ctx.fillText(midiToNote(m), 2, line + 14 + (hi - m) * 0); // label column
      break;
    }
  },

  setCursor(i) { this.cursor = i; },
};
Roll.cursor = 0;

/* ------------------------------------------------------------ keyboard --- */

const Keyboard = {
  lo: 48,
  hi: 84,
  keys: new Map(),
  handlers: [],

  onPress(fn) { this.handlers.push(fn); },

  init() {
    const el = document.getElementById('keyboard');
    this.el = el;
    this.render();
    el.addEventListener('pointerdown', (e) => this.pointer(e, true));
    el.addEventListener('pointerup', () => this.releaseAll());
    el.addEventListener('pointercancel', () => this.releaseAll());
    el.addEventListener('pointerleave', () => this.releaseAll());
  },

  render() {
    const el = this.el;
    if (!el) return;
    el.innerHTML = '';
    this.keys.clear();
    const white = [];
    for (let m = this.lo; m <= this.hi; m++) if (!isBlack(m)) white.push(m);
    const wW = 100 / white.length;

    white.forEach((m, i) => {
      const d = document.createElement('div');
      d.className = 'key-w';
      d.style.left = (i * wW) + '%';
      d.style.width = wW + '%';
      d.dataset.midi = m;
      if (m % 12 === 0) d.textContent = midiToNote(m);
      el.appendChild(d);
      this.keys.set(m, d);
    });

    // Black keys: positioned by the gap between their two white neighbours.
    for (let m = this.lo; m <= this.hi; m++) {
      if (!isBlack(m)) continue;
      const leftWhite = white.indexOf(m - 1);
      if (leftWhite < 0) continue;
      const d = document.createElement('div');
      d.className = 'key-b';
      d.style.left = ((leftWhite + 1) * wW - wW * 0.30) + '%';
      d.style.width = (wW * 0.6) + '%';
      d.dataset.midi = m;
      el.appendChild(d);
      this.keys.set(m, d);
    }
  },

  midiAt(e) {
    const r = this.el.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width * 100;
    const els = [...this.el.querySelectorAll('[data-midi]')];
    // Black keys sit on top, so test them first.
    const blacks = els.filter((el) => el.classList.contains('key-b'));
    for (const el of blacks) {
      const l = parseFloat(el.style.left);
      const w = parseFloat(el.style.width);
      if (x >= l && x <= l + w) return +el.dataset.midi;
    }
    for (const el of els) {
      if (!el.classList.contains('key-w')) continue;
      const l = parseFloat(el.style.left);
      const w = parseFloat(el.style.width);
      if (x >= l && x <= l + w) return +el.dataset.midi;
    }
    return null;
  },

  pointer(e, down) {
    if (!down) return;
    const m = this.midiAt(e);
    if (m == null) return;
    e.preventDefault();
    this.light(m, true);
    Sound.note([midiToNote(m)], 0.7).catch(() => {});
    for (const fn of this.handlers) fn(m);
    setTimeout(() => this.light(m, false), 180);
  },

  releaseAll() {},

  light(midi, on) {
    const el = this.keys.get(midi);
    if (el) el.classList.toggle('down', !!on);
  },

  highlight(midi) {
    for (const [m, el] of this.keys) el.classList.toggle('key-target', m === midi);
  },
};

/* ----------------------------------------------------------------- game -- */

const Game = {
  lesson: null,
  events: [],
  cursor: 0,
  pending: null,
  attemptsForCurrent: 0,
  attemptsPerNote: [],
  mistakes: 0,
  mistakesFinalThird: [],
  running: false,
  finished: false,
  metronome: false,
  metroId: null,

  load(lesson, song) {
    this.lesson = lesson;
    this.song = song || null;
    this.events = buildEvents(lesson, song);
    this.reset();
    Roll.setNotes(this.events, 0);
    Roll.setCursor(0);
    UI.renderFeedback('info', this.events.length
      ? 'Stiskni Spustit a hraj. Appka počká na správnou notu.'
      : 'Tahle lekce se nehodnotí — jen si hraj.');
  },

  reset() {
    this.cursor = 0;
    this.pending = null;
    this.attemptsForCurrent = 0;
    this.attemptsPerNote = [];
    this.mistakes = 0;
    this.mistakesFinalThird = [];
    this.finished = false;
    this.hearts = 3;
    this.updateHud();
    Roll.setCursor(0);
  },

  start() {
    if (!this.events.length) return;
    this.reset();
    this.running = true;
    this.startedAt = performance.now();
    UI.renderFeedback('info', 'Hraj!');
    Roll.pos = this.events[0].start;
    this.advanceTo(0);
    if (this.metronome) this.startMetronome();
  },

  stop() {
    this.running = false;
    Stopwatch && Stopwatch.stop();
    if (this.metroId) { clearInterval(this.metroId); this.metroId = null; }
  },

  startMetronome() {
    const bpm = (this.song && this.song.tempo) || this.lesson.tempo || 80;
    if (this.metroId) clearInterval(this.metroId);
    this.metroId = setInterval(() => {
      Tone.getTransport();
      Sound.note(['C6'], 0.05);
    }, 60000 / bpm);
  },

  /** Move the read cursor to the next unfinished event. */
  advanceTo(i) {
    this.cursor = i;
    Roll.setCursor(i);
    while (i < this.events.length && this.events[i].rest) i++;
    if (i >= this.events.length) return this.finish();
    const ev = this.events[i];
    this.pending = new Set(ev.midis);
    this.attemptsForCurrent = 0;
    Roll.pos = ev.start;
    Keyboard.highlight(ev.midis.length === 1 ? ev.midis[0] : null);
    this.updateHud();
  },

  onNote(midi) {
    if (!this.running || this.finished) return;
    const ev = this.events[this.cursor];
    if (!ev) return;

    if (this.pending && this.pending.has(midi)) {
      this.pending.delete(midi);
      const ok = ev.midis.length - this.pending.size;
      if (this.pending.size === 0) {
        this.attemptsForCurrent += 1;
        this.attemptsPerNote.push(this.attemptsForCurrent);
        this.mistakesFinalThird.push(0);
        UI.renderFeedback('ok', pick(['Správně!', 'Dobře!', 'Jedeš!', 'Přesně tak.']));
        this.advanceTo(this.cursor + 1);
      } else {
        UI.renderFeedback('ok', 'Ještě ' + this.pending.size + ' tón' + (this.pending.size > 1 ? 'y' : ''));
      }
      return;
    }

    // Wrong note.
    this.attemptsForCurrent += 1;
    if (this.attemptsForCurrent === 1) this.mistakes += 1;
    this.mistakesFinalThird.push(1);
    this.hearts = Math.max(0, 3 - this.mistakes);
    const expect = midiToNote(ev.midis[0]);
    UI.renderFeedback('bad', 'Tady je ' + expect + ' — zkus to znovu.');
    this.updateHud();
    if (this.hearts === 0) {
      this.stop();
      this.finished = true;
      UI.renderFeedback('bad', 'Došla srdce. Nic jsi neztratil — dej Spustit a jdeme znovu.');
      this.submit(0);
    }
  },

  /** Accuracy = notes hit / notes attempted-in-full. */
  accuracy() {
    const done = this.attemptsPerNote.length;
    if (!done || !this.events.length) return 0;
    const weights = this.attemptsPerNote.map((a) => (a === 1 ? 1 : a === 2 ? 0.6 : 0.3));
    return Math.min(1, weights.reduce((s, x) => s + x, 0) / this.events.length);
  },

  mistakesInFinalThird() {
    if (!this.mistakesFinalThird.length) return 0;
    const third = Math.ceil(this.mistakesFinalThird.length / 3);
    return this.mistakesFinalThird.slice(-third).reduce((a, b) => a + b, 0);
  },

  async finish() {
    if (this.finished) return;
    this.finished = true;
    this.stop();
    const acc = this.accuracy();
    const stars = starsFor(acc, this.mistakesInFinalThird());
    const xp = this.attemptsPerNote.reduce((s, a) => s + xpForNote(a), 0);
    UI.renderFeedback(stars > 0 ? 'ok' : 'bad',
      'Dokončeno — přesnost ' + Math.round(acc * 100) + ' %, ' + '★'.repeat(stars)
      + '☆'.repeat(3 - stars) + ', +' + xp + ' XP');
    await this.submit(stars);
  },

  async submit(stars) {
    if (!this.attemptsPerNote.length && !this.events.length) return;
    const body = {
      lesson_id: this.lesson.id,
      accuracy: this.accuracy(),
      mistakes: this.mistakes,
      mistakes_final_third: this.mistakesInFinalThird(),
      attempts_per_note: this.attemptsPerNote.length ? this.attemptsPerNote : undefined,
      local_date: localDate(),
    };
    try {
      const res = await Api.post('/attempt', body);
      App.applyStats(res.stats);
      for (const b of res.new_badges || []) App.toast('Odznak: ' + b.name + ' — ' + b.hint);
      if (res.outcome && res.outcome.first_completion) App.toast('Lekce splněna!');
      await App.loadPlan();
    } catch (err) {
      App.toast('Postup se nepodařilo uložit: ' + err.message, true);
    }
  },

  updateHud() {
    const h = document.getElementById('hud-hearts');
    const left = this.hearts == null ? 3 : this.hearts;
    h.textContent = '♥'.repeat(left) + '♡'.repeat(Math.max(0, 3 - left));
  },
};

/* pure, mirrored from gamification.py so the UI can preview without a round trip */
function xpForNote(a) { return a === 1 ? 10 : a === 2 ? 5 : 2; }
function starsFor(acc, mistakesFinalThird) {
  if (acc >= 0.95) return mistakesFinalThird === 0 ? 3 : 2;
  if (acc >= 0.80) return 2;
  if (acc >= 0.60) return 1;
  return 0;
}

function buildEvents(lesson, song) {
  const toEvent = (n, i) => {
    const parts = String(n).split('+');
    const midis = parts.map(noteToMidi).filter((x) => x != null);
    return midis.length ? { midis, start: 0, duration: 1, i } : null;
  };

  if (lesson.mode === 'song' && song) {
    return song.notes.map((n, i) => ({
      midis: [noteToMidi(n.pitch)].filter((x) => x != null),
      start: n.start,
      duration: n.duration,
      i,
    })).filter((e) => e.midis.length);
  }

  if (lesson.mode === 'scale') {
    const root = noteToMidi(lesson.root || 'C4');
    const steps = lesson.scale_type === 'minor' ? [0, 2, 3, 5, 7, 8, 10, 12] : [0, 2, 4, 5, 7, 9, 11, 12];
    return steps.map((s, i) => ({
      midis: [root + s], start: i, duration: 1, i,
    }));
  }

  if (Array.isArray(lesson.notes)) {
    return lesson.notes.map((n, i) => {
      const e = toEvent(n, i);
      if (!e) return null;
      e.start = i;
      e.duration = 1;
      return e;
    }).filter(Boolean);
  }

  return [];
}

/* ------------------------------------------------------------------ ui --- */

const SHEET_HELP = {
  tour: {
    title: 'Prohlídka MiniLabu',
    intro: 'Projdi si nástroj, než začneš hrát. Odbav je v tomto pořadí.',
    steps: [
      'Zahraj libovolnou klávesu — ozve se zvuk a uvidíš, jak svítí klávesa na obrazovce.',
      'Podívej se na displej MiniLabu. Ukazuje název presetu.',
      'Zmáčkni Shift — pady 1–3 se rozsvítí modře. To je druhá vrstva, bez které nenajdeš skoro nic.',
      'Zahraj celou stupnici nahoru a dolů, ať cítíš rozestupy mezi tóny.',
      'Klikej na klávesy myší nebo prstem — jde to i bez připojeného MiniLabu.',
    ],
    auto: null,
  },
  octave: {
    title: 'Octáva na MiniLabu',
    intro: 'Oct+ a Oct- posouvají klávesnici. Když se do toho zamotáš, oba naráz to vrátí.',
    steps: [
      'Zahraj C. Pak zmáčkni Oct+ a hraj stejnou klávesu — zní o oktávu výš.',
      'Zmáčkni Oct- dvakrát, jsi o oktávu níž.',
      'Zmáčkni Oct+ i Oct- současně. Vše se vrátí do základu (tlačítko zhasne).',
      'Zkus to samé se Shift + Oct± — to je transpozice po půltónech.',
    ],
  },
  transpose: {
    title: 'Transpozice',
    intro: 'Shift + Oct± posune klávesnici po půltónech. Tlačítko při tom svítí modře.',
    steps: [
      'Zahraj C a zapamatuj si zvuk.',
      'Shift + Oct+ dvakrát — teď hraješ o dva půltóny výš, ale prsty děláš totéž.',
      'Zkontroluj displej, ukazuje transpozici.',
      'Vrať to: Shift + Oct- dvakrát, pak porovnej s prvním krokem.',
    ],
  },
  'tap-tempo': {
    title: 'Tap tempo',
    intro: 'Když si nejsi jistý tempem, nech si ho vyklepat. Shift + Pad 8, aspoň čtyřikrát.',
    steps: [
      'Shift + Pad 8 čtyřikrát v tempu, které chceš.',
      'Zahraj písničku v tom tempu — mělo by ti to sedět.',
      'Zkus to znovu pomaleji a všimni si, že se arpeggiator zpomalil taky.',
    ],
  },
  'arp-on-off': {
    title: 'Arpeggiator: zapnout a vypnout',
    intro: 'Shift + Pad 1. Zelenomodrá = běží, tmavě modrá = stojí.',
    steps: [
      'Podrž Shift a koukni na Pad 1. Tmavě modrá znamená, že arpeggiator stojí.',
      'Shift + Pad 1 — Pad 1 zmodrá a na displeji se objeví ikonka čtyř teček.',
      'Zahraj a drž tři noty. Místo akordu se ozve rozkládaný pattern.',
      'Shift + Pad 1 znovu — vypnuto, zase slyšíš akord.',
    ],
  },
  'arp-knobs': {
    title: 'Arpeggiator: osm knobů',
    intro: 'Shift + podržet Pad 1 = editační režim. Osm knobů = osm parametrů. Tohle je celý trik.',
    steps: [
      'Shift + podrž Pad 1 asi vteřinu, dokud se neobjeví editační obrazovka.',
      'Otoč knobem 1 — zapíná a vypíná arpeggiator.',
      'Otoč knobem 3 (Division) a poslouchej, jak se mění hustota.',
      'Otoč knobem 4 (Swing). Nad 60 % to začne „švihat".',
      'Otoč knobem 8 (Octave Range) na 2 a drž akord.',
      'Shift + krátce Pad 1 = návrat. Nezapomeň, jinak ti knobyy nebudou ovládat zvuk.',
    ],
  },
  'arp-mode': {
    title: 'Arpeggiator: Mode, Division, Swing',
    intro: 'Tohle dělá z arpeggia hudbu místo cvičení.',
    steps: [
      'Drž akord a projdi knobem 2 všechny režimy: Up, Down, Inc, Exc, Rand, Order.',
      'Nech na Order a hraj noty v jiném pořadí, než je má akord. Zahraje je v tom, jak jsi je zmáčkl.',
      'Zkus Division 1/8 a pak 1/8T — trioly zní úplně jinak než swing.',
      'Nech to běžet a hraj — až ti to sedne, máš vyhráno.',
    ],
  },
  'arp-chord-hold': {
    title: 'Arpeggio + Chord Mode + Hold',
    intro: 'Nejlepší věc na MiniLabu. Jedním prstem měníš tóninu a druhá ruka má volno.',
    steps: [
      'Shift + podržet Hold a nahraj akord (nejnižší nota první).',
      'Zapni Chord Mode: Shift + Hold.',
      'Zapni arpeggiator: Shift + Pad 1.',
      'Zapni Hold. Teď hraj jednu notu za druhou — arpeggio běží a transponuje se.',
      'Změň Mode na Up a poslouchej rozdíl.',
    ],
  },
  'chord-mode': {
    title: 'Chord Mode',
    intro: 'Jeden prst zahraje celý akord. Akord zůstane v paměti i po vypnutí.',
    steps: [
      'Shift + podrž Hold (asi vteřinu), dokud displej nevyzve k zadání akordu.',
      'Zahraj C, pak E, pak G — nejnižší notu první, jinak se akord otočí.',
      'Pusť obě tlačítka. Chord Mode se zapne sám.',
      'Zahraj jednu notu kdekoliv na klávesách — ozve se celý akord.',
      'Zahraj jinou notu — akord se posune s ní.',
      'Shift + Hold znovu = vypnuto.',
    ],
  },
  hold: {
    title: 'Hold',
    intro: 'Hold drží jen noty, které držíš současně. Není to sustain pedál — a to plete skoro každého.',
    steps: [
      'Zmáčkni Hold (rozsvítí se) a zahraj C a E naráz. Pusť je. Drží.',
      'Teď zahraj jednu notu. Předchozí se zastavily a drží ta nová.',
      'Zahraj tři noty naráz, pak další tři. Posloucháš, jak se mění harmonie.',
      'Vypni Hold a porovnej s tím, jak se chová sustain pedál, pokud ho znáš.',
    ],
  },
  'pads-bank-a': {
    title: 'Pady, banka A',
    intro: 'Pady posílají noty 36–43 na kanálu 10 — to je v MIDI kanál bicích.',
    steps: [
      'Postupně zmáčkni všech osm padů a poslouchej, čím se liší.',
      'Zahraj virbl: Pad 2 a Pad 5 střídavě v rovných dobách.',
      'Zahraj se silou — pady snímají, jak silně do nich mlátíš.',
      'Pad 1 a Pad 5 drž — všimni si tlaku (poly pressure).',
    ],
  },
  'pads-bank-b': {
    title: 'Pady, banka B',
    intro: 'Shift + Pad 2 přepne druhou banku — noty 44–51. Dohromady 16 zvuků.',
    steps: [
      'Shift + Pad 2. Pady změní barvu.',
      'Zahraj všech osm a porovnej s bankou A.',
      'Přepni zpět a zahraj virbl v obou bankách — teď máš šestnáct zvuků pod rukama.',
    ],
  },
  'pads-beat': {
    title: 'Rytmus na padech',
    intro: 'Základní beat: kopák na 1 a 3, virbl na 2 a 4.',
    steps: [
      'Pomalu: kopák, virbl, kopák, virbl — do rovných dob.',
      'Přidej hatky na osminky mezi to.',
      'Zapni metronom a drž to s ním.',
      'Přidej akcent na první dobu.',
    ],
  },
  'pads-with-keys': {
    title: 'Pady při hraní',
    intro: 'Arpeggiator pady nespouští. Bicí si tak drží vlastní cestu.',
    steps: [
      'Levou rukou drž akord na klávesách, pravou hraj beat na padech.',
      'Zapni arpeggiator — pady musí zůstat rytmické, ne rozkládané.',
      'Vydrž to celý jeden osmitaktový cyklus.',
    ],
  },
  faders: {
    title: 'Fadery',
    intro: 'Čtyři fadery na dynamiku a barvu. Hrát potichu a přidat je stejná dovednost jako správná nota.',
    steps: [
      'Hraj akord a pomalu přejížděj faderem nahoru a dolů.',
      'Zahraj písničku a začni pianissimo, skonči forte.',
      'Vyzkoušej, který fader na co reaguje u zvoleného zvuku.',
    ],
  },
  knobs: {
    title: 'Knoby',
    intro: 'Osm otočných knobů. V ARTURIA režimu se mapují samy.',
    steps: [
      'Zahraj a drž notu, druhou rukou otoč knobem 1.',
      'Projdi všech osm a všimni si, co dělají.',
      'Nastav zvuk tak, aby se ti líbil, a hraj dál.',
    ],
  },
  'touch-strips': {
    title: 'Dotykové pásky',
    intro: 'Levý pásek se sám vrací (pitch bend), pravý zůstane, kde ho necháš (modulace).',
    steps: [
      'Přejeď prstem po levém pásku a pusť — zvuk se vrátí do základní výšky.',
      'Přejeď po pravém pásku nahoru a pusť — zůstane tam.',
      'Vrať pravý pásek dolů na nulu. Tomu se říká „modulace zaseknutá nahoru" a je to nejčastější chyba začátečníka.',
      'Zahraj notu a při tom použij oba pásky.',
    ],
  },
  'import-midi': {
    title: 'Vlastní cover',
    intro: 'Nahraj si MIDI, které chceš umět. Tohle je důvod, proč to celé děláš.',
    steps: [
      'Stáhni si MIDI soubor, který chceš hrát.',
      'Nahraj ho tlačítkem níž.',
      'Zahraj ho ve wait režimu — appka počká na každou notu.',
      'Až ti to půjde, zkus tempo.',
    ],
  },
};

const UI = {
  renderFeedback(kind, text) {
    const el = document.getElementById('feedback');
    el.className = 'feedback ' + (kind || '');
    el.textContent = text || '';
  },

  renderPlan() {
    const tree = document.getElementById('plan-tree');
    if (!tree || !App.plan) return;
    tree.innerHTML = '';

    for (const mod of App.plan.modules) {
      const box = document.createElement('div');
      box.className = 'mod' + (mod.unlocked ? '' : ' locked') + (mod.passed ? ' passed' : '');
      if (App.openModule === mod.id) box.classList.add('open');

      const head = document.createElement('button');
      head.className = 'mod-head';
      head.innerHTML = '<span class="mod-num">' + mod.id.slice(1) + '</span>'
        + '<span><span class="mod-title">' + esc(mod.title) + '</span>'
        + '<span class="mod-goal">' + esc(mod.goal || '') + '</span></span>';
      head.onclick = () => {
        App.openModule = App.openModule === mod.id ? null : mod.id;
        this.renderPlan();
      };
      box.appendChild(head);

      const list = document.createElement('div');
      list.className = 'lessons';
      for (const lesson of mod.lessons) {
        const b = document.createElement('button');
        const p = lesson.progress || {};
        const stars = '★'.repeat(p.best_stars || 0) + '☆'.repeat(3 - (p.best_stars || 0));
        b.className = 'lesson'
          + (lesson.unlocked ? '' : ' locked')
          + (App.lesson && App.lesson.id === lesson.id ? ' active' : '');
        b.innerHTML = '<span>' + esc(lesson.title) + '</span>'
          + '<span class="lesson-stars">' + (p.best_stars ? stars : '') + '</span>';
        if (lesson.unlocked) b.onclick = () => App.selectLesson(lesson);
        else b.title = 'Nejdřív dokonči předchozí lekci.';
        list.appendChild(b);
      }
      box.appendChild(list);
      tree.appendChild(box);
    }
  },

  renderStats(data) {
    const s = data.stats;
    const lvl = data.level;
    const badges = data.all_badges.map((b) => {
      const earned = data.earned_badges[b.id];
      return '<div class="badge ' + (earned ? 'earned' : 'locked') + '">'
        + '<b>' + esc(b.name) + '</b><span>' + esc(b.hint) + '</span></div>';
    }).join('');
    const recent = (data.recent || []).slice(0, 12).map((a) =>
      '<li>' + esc(a.local_date) + ' · ' + esc(a.lesson_id) + ' · '
      + Math.round(a.accuracy * 100) + ' % · ' + '★'.repeat(a.stars) + '</li>').join('');

    document.getElementById('sheet-body').innerHTML = `
      <h2>Postup</h2>
      <div class="stat-grid">
        <div class="stat"><b>${lvl.level}</b><span>level</span></div>
        <div class="stat"><b>${s.xp}</b><span>XP</span></div>
        <div class="stat"><b>${s.streak}</b><span>dní v řadě (rekord ${s.best_streak})</span></div>
        <div class="stat"><b>${s.lessons_completed}</b><span>lekcí splněno</span></div>
        <div class="stat"><b>${s.total_stars}</b><span>hvězd celkem</span></div>
        <div class="stat"><b>${Math.round((s.best_accuracy || 0) * 100)} %</b><span>nejlepší přesnost</span></div>
      </div>
      <h3>Odznaky</h3>
      <div class="badges">${badges}</div>
      <h3>Poslední pokusy</h3>
      <ul>${recent || '<li>Zatím nic.</li>'}</ul>`;
  },
};

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"]/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}
function pick(a) { return a[Math.floor(Math.random() * a.length)]; }
function localDate() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

/* ----------------------------------------------------------------- app --- */

const Stopwatch = { stop() {} };

const App = {
  plan: null,
  lesson: null,
  openModule: null,

  async boot() {
    Keyboard.init();
    Roll.init();
    Sound.select(Sound.voiceId);

    Midi.onNote((m) => Game.onNote(m));
    Keyboard.onPress((m) => Game.onNote(m));
    Midi.init();

    document.getElementById('btn-run').onclick = () => this.run();
    document.getElementById('btn-sound').onclick = () => Sound.cycle();
    document.getElementById('btn-stats').onclick = () => this.showStats();
    document.getElementById('sheet-close').onclick = () =>
      document.getElementById('sheet').hidden = true;
    document.getElementById('btn-metronome').onclick = (e) => {
      Game.metronome = !Game.metronome;
      e.target.classList.toggle('good', Game.metronome);
      if (Game.running) Game.metronome ? Game.startMetronome() : Game.stop();
      this.toast(Game.metronome ? 'Metronom zapnutý' : 'Wait režim (metronom vypnutý)');
    };
    document.getElementById('btn-midi').onclick = () => {
      if (Midi.inputs.length) {
        const i = Midi.inputs.findIndex((x) => x.id === Midi.activeId);
        const next = Midi.inputs[(i + 1) % Midi.inputs.length];
        Midi.activeId = next.id;
        document.getElementById('btn-midi').textContent = 'Klávesy: ' + next.name.slice(0, 22);
      } else {
        this.toast('Zapoj MiniLab přes USB a obnov stránku.', true);
      }
    };

    try {
      const h = await Api.get('/../healthz').catch(() => null);
      if (h && h.version) document.getElementById('ver').textContent = h.version;
    } catch (e) { /* version is cosmetic */ }

    await this.loadPlan();
    try {
      this.applyStats((await Api.get('/stats?today=' + localDate())).stats);
    } catch (e) { /* stats are cosmetic until the first attempt */ }
  },

  async loadPlan() {
    const data = await Api.get('/plan');
    this.plan = data;
    this.songs = data.songs;
    if (!this.openModule) {
      const first = data.modules.find((m) => !m.passed) || data.modules[0];
      this.openModule = first.id;
    }
    UI.renderPlan();
  },

  applyStats(s) {
    if (!s) return;
    document.getElementById('hud-level').textContent = s.level;
    document.getElementById('hud-streak').textContent = s.streak;
    const floor = (s.level - 1) ** 2 * 50;
    const next = s.level ** 2 * 50;
    const ratio = next > floor ? (s.xp - floor) / (next - floor) : 0;
    document.getElementById('xp-fill').style.width = Math.round(ratio * 100) + '%';
    document.getElementById('xp-text').textContent =
      (next - s.xp) + ' XP do levelu ' + (s.level + 1);
  },

  async selectLesson(lesson) {
    this.lesson = lesson;
    UI.renderPlan();
    document.getElementById('lesson-title').textContent = lesson.title;
    document.getElementById('lesson-why').textContent = lesson.why || '';
    document.getElementById('btn-run').disabled = false;
    document.getElementById('btn-run').textContent = 'Spustit';
    Game.stop();
    Game.running = false;

    if (lesson.mode === 'function') {
      this.renderFunction(lesson);
      return;
    }
    document.getElementById('fx-strip').hidden = true;

    let song = null;
    if (lesson.mode === 'song' && lesson.song_id) {
      song = await Api.get('/songs/' + lesson.song_id);
    }
    Game.load(lesson, song);
    Roll.resize();
  },

  renderFunction(lesson) {
    const help = SHEET_HELP[lesson.function] || {
      title: lesson.title, intro: 'Projdi kroky a odklikej je.', steps: ['Zahraj a poslouchej.'],
    };
    const strip = document.getElementById('fx-strip');
    strip.hidden = false;
    strip.innerHTML = '';

    const box = document.createElement('div');
    box.innerHTML = '<h2>' + esc(help.title) + '</h2><p>' + esc(help.intro) + '</p>';

    const ol = document.createElement('ol');
    ol.className = 'steps';
    help.steps.forEach((text, i) => {
      const li = document.createElement('li');
      li.textContent = text;
      li.onclick = () => {
        li.classList.toggle('done');
        const done = ol.querySelectorAll('li.done').length;
        document.getElementById('btn-run').textContent =
          'Hotovo (' + done + '/' + help.steps.length + ')';
        if (done === help.steps.length) {
          Game.lesson = lesson;
          Game.events = help.steps.map((_, k) => ({ midis: [], start: k, duration: 1, rest: true }));
          Game.attemptsPerNote = help.steps.map(() => 1);
          Game.mistakes = 0;
          Game.mistakesFinalThird = help.steps.map(() => 0);
          Game.finished = false;
          UI.renderFeedback('info', 'Všechno odklikané — dej Spustit a uloží se to.');
          document.getElementById('btn-run').disabled = false;
        }
      };
      ol.appendChild(li);
    });
    box.appendChild(ol);

    if (lesson.function === 'import-midi') {
      const inp = document.createElement('input');
      inp.type = 'file';
      inp.accept = '.mid,.midi';
      inp.className = 'btn';
      inp.onchange = async () => {
        const f = inp.files[0];
        if (!f) return;
        await Api.post('/imports', { name: f.name }).catch(() => {});
        this.toast('Uloženo: ' + f.name + '. Import do not prohlížeče je další krok.');
      };
      box.appendChild(inp);
    }

    strip.appendChild(box);
    document.getElementById('btn-run').disabled = true;
    document.getElementById('btn-run').textContent = 'Spustit';
    UI.renderFeedback('info', 'Odklikej kroky vlevo. Až budou všechny, dej Spustit.');
  },

  run() {
    const lesson = this.lesson;
    if (!lesson) return;
    if (lesson.mode === 'function') {
      Game.lesson = lesson;
      Game.attemptsPerNote = Game.attemptsPerNote.length ? Game.attemptsPerNote : [1];
      Game.finished = false;
      Game.submit(0);
      document.getElementById('btn-run').textContent = 'Spustit';
      return;
    }
    document.getElementById('btn-run').textContent = 'Znovu';
    Game.start();
  },

  async showStats() {
    try {
      const data = await Api.get('/stats?today=' + localDate());
      UI.renderStats(data);
      document.getElementById('sheet').hidden = false;
    } catch (e) {
      this.toast('Nepodařilo se načíst postup: ' + e.message, true);
    }
  },

  toast(text, bad) {
    const el = document.getElementById('toast');
    el.textContent = text;
    el.style.borderColor = bad ? 'var(--bad)' : 'var(--accent)';
    el.hidden = false;
    clearTimeout(this._toastId);
    this._toastId = setTimeout(() => { el.hidden = true; }, 4200);
  },
};

document.addEventListener('DOMContentLoaded', () => {
  App.boot().catch((e) => App.toast('Chyba startu: ' + e.message, true));
});

// Browsers refuse to start an AudioContext without a user gesture. Sound.init()
// is called on load for the UI label, but the actual resume only happens on
// the first tap - without this the first key press was silent.
document.addEventListener('pointerdown', () => Sound.init().catch(() => {}), { once: true });
document.addEventListener('keydown', () => Sound.init().catch(() => {}), { once: true });
