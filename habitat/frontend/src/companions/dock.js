import * as THREE from 'three';
import { loadAnimal, setAnimalMood } from './animals.js';

// The companion dock: five animals along the bottom of the screen, each 1/10 of the screen height
// (configurable via companions.scale). They take turns talking; click one to hear its next line.

const ORDER = ['fox', 'flamingo', 'parrot', 'stork', 'horse'];
const SLOT_X_WIDE = [0.08, 0.23, 0.38, 0.53, 0.68]; // fraction of screen width
const SLOT_X_NARROW = [0.0, 0.19, 0.38, 0.57, 0.76];
const VOICE_KEY = 'habitat.voice';

export class Dock {
  constructor(canvas, bubbleLayer) {
    this.canvas = canvas;
    this.layer = bubbleLayer;
    this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.scene = new THREE.Scene();
    this.scene.add(new THREE.HemisphereLight('#fff6e8', '#4a3b5c', 2.2));
    const key = new THREE.DirectionalLight('#ffffff', 2.0);
    key.position.set(2, 3, 4);
    this.scene.add(key);
    this.camera = new THREE.OrthographicCamera(-1, 1, 1, 0, 0.1, 50);
    this.camera.position.set(0, 0, 10); // frustum is offset by camera position, so keep it at the origin
    this.animals = {};
    this.state = {};
    this.speaking = null;
    this.lineIndex = {};
    this.lastAuto = 0;
    this.voiceOn = this._readVoicePref();
    this.scale = 0.1;
    this.ready = this._load();
    canvas.addEventListener('pointerdown', (e) => this._click(e));
    window.addEventListener('resize', () => this.resize());
    this.resize();
  }

  _readVoicePref() {
    try {
      const v = localStorage.getItem(VOICE_KEY);
      return v === null ? null : v === '1';
    } catch {
      return null;
    }
  }

  setVoice(on) {
    this.voiceOn = on;
    try { localStorage.setItem(VOICE_KEY, on ? '1' : '0'); } catch { /* ignore */ }
    if (!on && window.speechSynthesis) window.speechSynthesis.cancel();
  }

  async _load() {
    const loaded = await Promise.all(ORDER.map((k) => loadAnimal(k)));
    loaded.forEach((a, i) => {
      const holder = new THREE.Group();
      holder.add(a.object);
      this.scene.add(holder);
      const tag = document.createElement('div');
      tag.className = 'nametag';
      this.layer.appendChild(tag);
      const bubble = document.createElement('div');
      bubble.className = 'bubble';
      bubble.addEventListener('click', () => this.speakNext(a.kind, true));
      this.layer.appendChild(bubble);
      this.animals[a.kind] = { ...a, holder, tag, bubble, slot: i, hop: 0 };
    });
    this.resize();
  }

  setScale(scale) {
    this.scale = Math.max(0.05, Math.min(0.25, scale || 0.1));
    document.documentElement.style.setProperty('--dock-h', `${this.scale * 100}vh`);
    this.resize();
  }

  resize() {
    const w = this.canvas.clientWidth || window.innerWidth;
    const h = this.canvas.clientHeight || window.innerHeight * 0.118;
    this.renderer.setSize(w, h, false);
    // 1 world unit == animal height == `scale` of the window height (on a narrow phone, shrink so
    // all five still fit side by side)
    const unitPx = Math.min(window.innerHeight * this.scale, w / 6.4);
    const viewH = h / unitPx;
    const viewW = w / unitPx;
    this.camera.left = 0;
    this.camera.right = viewW;
    this.camera.top = viewH;
    this.camera.bottom = 0;
    this.camera.updateProjectionMatrix();
    this.unitPx = unitPx;
    const slots = w < 820 ? SLOT_X_NARROW : SLOT_X_WIDE;
    for (const a of Object.values(this.animals)) {
      a.holder.position.set(slots[a.slot] * viewW + 0.6, 0.02, 0);
      const cssX = (slots[a.slot] * viewW + 0.6) * unitPx;
      a.tag.style.left = `${cssX}px`;
      const half = Math.min(150, window.innerWidth * 0.32);
      a.bubble.style.left = `${Math.max(half + 8, Math.min(window.innerWidth - half - 8, cssX))}px`;
    }
  }

  setState(companions, voiceDefault) {
    if (this.voiceOn === null) this.voiceOn = Boolean(voiceDefault);
    const prev = this.state;
    this.state = Object.fromEntries(companions.map((c) => [c.animal, c]));
    for (const c of companions) {
      const a = this.animals[c.animal];
      if (!a) continue;
      a.tag.textContent = c.streak != null ? `${c.name} · ${c.streak}` : c.name;
      a.tag.classList.toggle('risk', Boolean(c.at_risk));
      setAnimalMood(a, c.message.mood);
    }
    // speak up when the top message changed (a streak went at-risk, a milestone, a new insight)
    const top = companions[0];
    const before = prev[top.animal];
    if (!this.speaking || !before || before.message.text !== top.message.text) {
      this.lineIndex = {};
      this.say(top.animal, top.message);
    }
  }

  speakNext(kind, fromClick = false) {
    const c = this.state[kind];
    if (!c) return;
    const lines = c.lines && c.lines.length ? c.lines : [c.message];
    const i = this.lineIndex[kind] === undefined ? 0 : (this.lineIndex[kind] + 1) % lines.length;
    this.lineIndex[kind] = i;
    const msg = i === 0 ? c.message : lines[i];
    this.say(kind, msg, fromClick);
  }

  say(kind, msg, fromClick = false) {
    const a = this.animals[kind];
    const c = this.state[kind];
    if (!a || !c || !msg) return;
    for (const other of Object.values(this.animals)) if (other !== a) other.bubble.classList.remove('show');
    a.bubble.className = `bubble ${msg.mood || ''}`;
    a.bubble.innerHTML = '';
    const who = document.createElement('div');
    who.className = 'who';
    who.textContent = `${c.name} the ${c.species}`;
    if (msg.by === 'claude') {
      const by = document.createElement('span');
      by.className = 'by';
      by.textContent = '· via Claude';
      who.appendChild(by);
    }
    const text = document.createElement('div');
    a.bubble.append(who, text);
    requestAnimationFrame(() => a.bubble.classList.add('show'));
    // typewriter, driven by elapsed time so a busy main thread can't stall it mid-sentence
    const full = msg.text;
    const started = performance.now();
    clearInterval(this._typer);
    this._typer = setInterval(() => {
      const n = Math.floor((performance.now() - started) / 12);
      text.textContent = full.slice(0, n);
      if (n >= full.length) clearInterval(this._typer);
    }, 30);
    a.hop = 1;
    this.speaking = { kind, until: performance.now() + Math.max(9000, full.length * 75) };
    this.lastAuto = performance.now();
    if (this.voiceOn && window.speechSynthesis && (fromClick || this._userGestured)) this._speak(c, full);
  }

  _speak(c, text) {
    const synth = window.speechSynthesis;
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.pitch = c.voice?.pitch ?? 1;
    u.rate = c.voice?.rate ?? 1;
    const voices = synth.getVoices().filter((v) => v.lang && v.lang.startsWith('en'));
    if (voices.length) u.voice = voices[ORDER.indexOf(c.animal) % voices.length];
    synth.speak(u);
  }

  _click(e) {
    this._userGestured = true;
    const rect = this.canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) / this.unitPx;
    let best = null;
    let bestD = Infinity;
    for (const a of Object.values(this.animals)) {
      const d = Math.abs(a.holder.position.x - x);
      if (d < bestD) {
        bestD = d;
        best = a;
      }
    }
    if (best && bestD < 0.9) this.speakNext(best.kind, true);
  }

  update(dt, t) {
    const now = performance.now();
    if (this.speaking && now > this.speaking.until) {
      const a = this.animals[this.speaking.kind];
      if (a) a.bubble.classList.remove('show');
      this.speaking = null;
    }
    // every ~40s the next animal with something worth saying pipes up
    if (!this.speaking && now - this.lastAuto > 40000 && Object.keys(this.state).length) {
      const ranked = Object.values(this.state).sort((x, y) => y.message.priority - x.message.priority);
      this._rot = ((this._rot ?? -1) + 1) % ranked.length;
      this.say(ranked[this._rot].animal, ranked[this._rot].message);
    }
    for (const a of Object.values(this.animals)) {
      const c = this.state[a.kind];
      const talking = this.speaking && this.speaking.kind === a.kind;
      if (a.mixer) {
        a.mixer.timeScale = talking ? 1.15 : c?.message?.mood === 'urgent' ? 1.4 : 0.55;
        a.mixer.update(dt);
      }
      a.hop = Math.max(0, a.hop - dt * 1.6);
      const hop = Math.sin(a.hop * Math.PI) * 0.12;
      const bob = Math.sin(t * 2 + a.slot) * (talking ? 0.025 : 0.01);
      a.holder.position.y = 0.02 + hop + bob;
      const urgent = c?.message?.mood === 'urgent';
      a.holder.rotation.z = urgent ? Math.sin(t * 18) * 0.02 * (Math.sin(t * 0.9) > 0.6 ? 1 : 0) : 0;
      if (a.object.children[0] && !a.mixer) a.object.children[0].rotation.y = Math.sin(t * 0.7 + a.slot) * 0.15;
    }
    this.renderer.render(this.scene, this.camera);
  }
}
