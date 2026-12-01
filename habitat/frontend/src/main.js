import * as THREE from 'three';
import './style.css';
import { api } from './api.js';
import { World } from './scene/world.js';
import { buildHouse, updateHouse, ROOM_DEFS } from './scene/house.js';
import { Avatar } from './scene/avatar.js';
import { BookWall } from './scene/bookwall.js';
import { VisionBoard } from './scene/visionboard.js';
import { Dock } from './companions/dock.js';
import { Hud } from './ui/hud.js';

const POLL_MS = 20000;
// when you start an activity, the animal that looks after it pipes up
const SPEAKER_FOR = { walk: 'fox', workout: 'fox', sleep: 'flamingo', language: 'parrot', reading: 'stork', vision: 'horse' };

const world = new World(document.getElementById('stage'));
const house = buildHouse(world.scene);
const bookWall = new BookWall(house.rooms.library);
let avatar = null;
let vision = null;
let state = null;
let viewing = 'follow';
let lastHashes = {};
const dock = new Dock(document.getElementById('dock-canvas'), document.getElementById('dock-bubbles'));

const hud = new Hud({
  refresh: () => refresh(),
  onRoom: (id) => goRoom(id),
  onVoice: (on) => {
    dock.setVoice(on);
    document.body.dataset.voice = on ? 'on' : 'off';
  },
});

function roomsList() {
  return Object.entries(ROOM_DEFS).map(([id, d]) => ({ id, name: d.name }));
}

function hash(obj) {
  return JSON.stringify(obj);
}

function spotFor(activity) {
  for (const room of Object.values(house.rooms)) {
    if (room.spots[activity]) {
      const sp = room.spots[activity];
      const world = room.origin.clone().add(new THREE.Vector3(...sp.pos));
      return { room, world, rotY: sp.rotY, pose: sp.pose };
    }
  }
  const r = house.rooms.studio;
  return { room: r, world: r.origin.clone(), rotY: 0, pose: 'stand' };
}

function goRoom(id) {
  document.body.classList.toggle('wallpaper', id === 'wallpaper');
  house.rooms.library.furniture.visible = id !== 'wallpaper';
  document.getElementById('wallpaper-bar').hidden = id !== 'wallpaper';
  viewing = id;
  if (id === 'overview') world.flyToView(house.overview.pos, house.overview.target);
  else if (id === 'follow') {
    world.userHoldUntil = 0;
    if (state) world.flyToView(house.rooms[state.avatar.room].view.pos, house.rooms[state.avatar.room].view.target);
  } else if (id === 'wallpaper') {
    const v = bookWall.wallpaperView();
    world.flyToView(v.pos, v.target);
    updateMonthLabel();
  } else if (house.rooms[id]) world.flyToView(house.rooms[id].view.pos, house.rooms[id].view.target);
  hud.renderRooms(roomsList(), state?.avatar.room, viewing);
}

function apply(next) {
  const first = !state;
  const prevActivity = state?.avatar.activity;
  state = next;
  hud.render(state);

  if (!avatar) {
    avatar = new Avatar(state.profile.avatar);
    world.scene.add(avatar.root);
    vision = new VisionBoard(house.rooms.vision, state.profile.avatar);
  }
  avatar.setMood(state.avatar.mood);
  if (state.avatar.activity !== prevActivity) {
    const spot = spotFor(state.avatar.activity);
    avatar.placeAt(spot.world, spot.rotY, spot.pose, first);
    if (viewing === 'follow' && (first || world.canAutoFollow())) {
      const v = house.rooms[state.avatar.room].view;
      world.flyToView(v.pos, v.target, first);
    }
    if (!first) hud.toast(`${state.avatar.label} → ${house.rooms[state.avatar.room].name}`);
  }

  const readingHash = hash(state.insights.reading);
  if (readingHash !== lastHashes.reading) {
    bookWall.setData(state.insights.reading);
    lastHashes.reading = readingHash;
    setupMonthSlider();
  }
  const visionHash = hash([state.vision, state.insights.forecast['6w']]);
  if (visionHash !== lastHashes.vision) {
    vision.setData(state.vision, state.insights.forecast);
    lastHashes.vision = visionHash;
  }
  dock.setScale(state.profile.companion_scale);
  dock.setState(state.companions, state.profile.voice);
  const speaker = SPEAKER_FOR[state.avatar.activity];
  if (!first && state.avatar.activity !== prevActivity && speaker) dock.speakNext(speaker);
  document.body.dataset.voice = dock.voiceOn ? 'on' : 'off';
  hud.renderRooms(roomsList(), state.avatar.room, viewing);
  const hour = new Date(state.avatar.local_time).getHours() + new Date(state.avatar.local_time).getMinutes() / 60;
  world.setTimeOfDay(Number.isFinite(hour) ? hour : new Date().getHours());
}

async function refresh() {
  try {
    const next = await api.state();
    await dock.ready;
    apply(next);
  } catch (e) {
    hud.toast(`Can't reach the Habitat server: ${e.message}`, 6000);
  }
}

// ------------------------------------------------------------------ wallpaper mode
function setupMonthSlider() {
  const months = bookWall.months();
  const slider = document.getElementById('wp-month');
  slider.max = Math.max(0, months.length - 1);
  slider.value = bookWall.monthIndex;
  updateMonthLabel();
}

function updateMonthLabel() {
  const months = bookWall.months();
  const m = months[bookWall.monthIndex];
  if (!m) return;
  const name = new Date(`${m.month}-01T00:00:00`).toLocaleString(undefined, { month: 'short', year: 'numeric' });
  const pct = Math.round((bookWall.factor - 1) * 100);
  document.getElementById('wp-month-label').textContent = `${name} · wall ${pct >= 0 ? '+' : ''}${pct}%`;
}

document.getElementById('wp-month').addEventListener('input', (e) => {
  bookWall.setMonth(Number(e.target.value));
  updateMonthLabel();
});

let replayTimer = null;
document.getElementById('wp-play').addEventListener('click', () => {
  clearInterval(replayTimer);
  let i = 0;
  bookWall.setMonth(0);
  replayTimer = setInterval(() => {
    i += 1;
    if (i >= bookWall.months().length) return clearInterval(replayTimer);
    bookWall.setMonth(i);
    document.getElementById('wp-month').value = i;
    updateMonthLabel();
  }, 900);
});

document.getElementById('wp-export').addEventListener('click', async () => {
  const v = bookWall.wallpaperView();
  const cam = new THREE.PerspectiveCamera(40, 16 / 9, 0.1, 100);
  cam.position.copy(v.pos);
  cam.lookAt(v.target);
  const m = bookWall.months()[bookWall.monthIndex];
  hud.toast('Rendering 3840×2160…');
  const furniture = house.rooms.library.furniture;
  const wasVisible = furniture.visible;
  furniture.visible = false;
  const blob = await world.snapshot(cam, 3840, 2160);
  furniture.visible = wasVisible;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `habitat-bookwall-${m ? m.month : 'now'}.png`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
});

document.getElementById('wp-close').addEventListener('click', () => goRoom('follow'));

// ------------------------------------------------------------------ loop
world.onUpdate((dt, t) => {
  if (!state) return;
  updateHouse(house, dt, t, state.avatar.room, state.avatar.activity, world.isNight);
  avatar?.update(dt, t);
  bookWall.update(dt, t);
  vision?.update(dt, t, state.avatar.room === 'vision');
  dock.update(dt, t);
});

// handy in the browser console: __habitat.bookWall, __habitat.world ...
window.__habitat = { world, house, bookWall, dock, get avatar() { return avatar; }, get state() { return state; } };

world.flyToView(house.overview.pos, house.overview.target, true);
world.start();
refresh();
setInterval(refresh, POLL_MS);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) refresh();
});
