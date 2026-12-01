import * as THREE from 'three';
import { at, box, canvasTexture, cyl, group, mat, rbox, sphere, labelSprite } from './kit.js';

// A two-storey dollhouse cut open at the front. 1 unit = 1 metre.
//   upper:  language | library (book wall) | vision board
//   ground: bedroom  | studio              | gym

export const ROOM_W = 8;
export const ROOM_H = 4;
export const ROOM_D = 6;
const GAP = 8.6;
const FLOOR_H = 4.3;

export const ROOM_DEFS = {
  bedroom: { name: 'Bedroom', col: -1, floor: 0, wall: '#5b4a6e', floorColor: '#8a6a4f' },
  studio: { name: 'Studio', col: 0, floor: 0, wall: '#d9cbb8', floorColor: '#9b7653' },
  gym: { name: 'Gym', col: 1, floor: 0, wall: '#a9c4c7', floorColor: '#4b4f57' },
  language: { name: 'Language lab', col: -1, floor: 1, wall: '#e2b86b', floorColor: '#8a6a4f' },
  library: { name: 'Library', col: 0, floor: 1, wall: '#55786a', floorColor: '#6d4c35' },
  vision: { name: 'Vision room', col: 1, floor: 1, wall: '#2f2b45', floorColor: '#7a5b44' },
};

export function roomOrigin(id) {
  const d = ROOM_DEFS[id];
  return new THREE.Vector3(d.col * GAP, d.floor * FLOOR_H, 0);
}

function windowPane(w, h) {
  const frame = box(w + 0.16, h + 0.16, 0.08, '#efe6da');
  const glass = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshStandardMaterial({ color: '#9cc6e8', emissive: '#9cc6e8', emissiveIntensity: 0.6, roughness: 0.2 }));
  glass.position.z = 0.045;
  const bar = box(0.05, h, 0.03, '#efe6da');
  bar.position.z = 0.06;
  const g = group(frame, glass, bar);
  g.userData.glass = glass;
  return g;
}

function shell(id) {
  const def = ROOM_DEFS[id];
  const g = new THREE.Group();
  const floor = box(ROOM_W + 0.2, 0.3, ROOM_D + 0.2, def.floorColor, { roughness: 0.75 });
  floor.position.y = -0.15;
  const back = box(ROOM_W + 0.2, ROOM_H, 0.2, def.wall);
  back.position.set(0, ROOM_H / 2, -ROOM_D / 2 - 0.1);
  const left = box(0.2, ROOM_H, ROOM_D + 0.2, def.wall);
  left.position.set(-ROOM_W / 2 - 0.1, ROOM_H / 2, 0);
  const right = left.clone();
  right.position.x = ROOM_W / 2 + 0.1;
  const skirting = box(ROOM_W, 0.12, 0.04, '#2a211b');
  skirting.position.set(0, 0.06, -ROOM_D / 2 + 0.02);
  g.add(floor, back, left, right, skirting);
  return g;
}

function rug(w, d, color) {
  const r = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 0.02, 40), mat(color, { roughness: 1 }));
  r.scale.set(w / 2, 1, d / 2);
  r.position.y = 0.012;
  r.receiveShadow = true;
  return r;
}

function lamp(color = '#ffd9a0') {
  const pole = cyl(0.025, 0.025, 1.5, '#2b2b2b');
  pole.position.y = 0.75;
  const base = cyl(0.18, 0.2, 0.04, '#2b2b2b');
  const shade = cyl(0.16, 0.26, 0.3, new THREE.MeshStandardMaterial({ color: '#f3e3c4', emissive: '#ffcf8a', emissiveIntensity: 0.3, roughness: 0.8 }), 24);
  shade.position.y = 1.55;
  const light = new THREE.PointLight(color, 0, 6, 1.6);
  light.position.y = 1.45;
  const g = group(base, pole, shade, light);
  g.userData.light = light;
  g.userData.shade = shade;
  return g;
}

function plant(scale = 1) {
  const pot = cyl(0.18, 0.13, 0.3, '#c2673f');
  pot.position.y = 0.15;
  const g = group(pot);
  const leafMat = mat('#3f8f4e');
  for (let i = 0; i < 7; i++) {
    const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.16, 10, 8), leafMat);
    leaf.scale.set(0.5, 1.6, 0.25);
    const a = (i / 7) * Math.PI * 2;
    leaf.position.set(Math.cos(a) * 0.08, 0.5 + (i % 2) * 0.1, Math.sin(a) * 0.08);
    leaf.rotation.set(Math.sin(a) * 0.5, a, Math.cos(a) * 0.5);
    leaf.castShadow = true;
    g.add(leaf);
  }
  g.scale.setScalar(scale);
  return g;
}

function chair(color = '#3d3d46') {
  const seat = rbox(0.5, 0.08, 0.5, color, 0.03);
  seat.position.y = 0.48;
  const back = rbox(0.5, 0.55, 0.07, color, 0.03);
  back.position.set(0, 0.8, -0.24);
  const stem = cyl(0.03, 0.03, 0.42, '#222');
  stem.position.y = 0.24;
  const foot = cyl(0.26, 0.26, 0.04, '#222', 5);
  foot.position.y = 0.03;
  return group(seat, back, stem, foot);
}

function desk(w = 1.6, color = '#c8a27a') {
  const top = rbox(w, 0.06, 0.75, color, 0.02);
  top.position.y = 0.75;
  const g = group(top);
  for (const sx of [-1, 1]) {
    const leg = box(0.05, 0.75, 0.65, '#3a3a3a');
    leg.position.set(sx * (w / 2 - 0.08), 0.375, 0);
    g.add(leg);
  }
  return g;
}

// ------------------------------------------------------------------ rooms
function bedroom(r) {
  const bedFrame = rbox(1.8, 0.35, 2.25, '#6b4b3a', 0.05);
  bedFrame.position.set(0, 0.18, 0);
  const mattress = rbox(1.7, 0.2, 2.1, '#f2ede6', 0.08);
  mattress.position.set(0, 0.45, 0.02);
  const blanket = rbox(1.74, 0.08, 1.3, '#7d6bb0', 0.04);
  blanket.position.set(0, 0.57, 0.42);
  const pillow = rbox(0.62, 0.14, 0.38, '#ffffff', 0.07);
  pillow.position.set(-0.4, 0.61, -0.78);
  const pillow2 = pillow.clone();
  pillow2.position.x = 0.4;
  const head = rbox(1.9, 1.0, 0.1, '#4e3629', 0.04);
  head.position.set(0, 0.55, -1.15);
  const bed = at(group(bedFrame, mattress, blanket, pillow, pillow2, head), -1.4, 0, -1.65);
  const stand = rbox(0.5, 0.5, 0.45, '#6b4b3a', 0.04);
  stand.position.set(0.3, 0.25, -2.55);
  const l = lamp('#ffb870');
  l.scale.setScalar(0.55);
  l.position.set(0.3, 0.5, -2.55);
  const win = windowPane(1.6, 1.3);
  win.position.set(2.1, 2.3, -ROOM_D / 2 + 0.02);
  const dresser = rbox(1.3, 0.9, 0.5, '#8b6a52', 0.04);
  dresser.position.set(2.6, 0.45, -2.6);
  r.group.add(bed, stand, l, win, dresser, rug(3.2, 2.2, '#4e406b'), at(plant(0.9), 3.5, 0, -1.6));
  r.lamps.push(l);
  r.windows.push(win);
  // "Zzz" that floats when asleep
  const z = labelSprite('z z z', { color: '#d9d2ff', bg: 'rgba(0,0,0,0)', worldHeight: 0.4 });
  z.position.set(-1.3, 1.4, -2.2);
  z.visible = false;
  r.group.add(z);
  r.anim.push((dt, t, active) => {
    z.visible = active;
    z.position.y = 1.3 + ((t * 0.25) % 1) * 0.6;
    z.material.opacity = 1 - ((t * 0.25) % 1);
  });
  r.spots.sleep = { pos: [-1.4, 0.66, -1.85], rotY: 0, pose: 'sleep' };
}

function studio(r) {
  const d = at(desk(1.7), 1.3, 0, -1.6);
  // monitor sits off to the side so the camera can still see your face
  const monitor = rbox(0.8, 0.46, 0.05, '#1a1a1f', 0.03);
  monitor.position.set(1.95, 1.08, -1.4);
  monitor.rotation.y = Math.PI + 0.45;
  const screenGlow = new THREE.Mesh(new THREE.PlaneGeometry(0.72, 0.39), new THREE.MeshStandardMaterial({ color: '#6fb7ff', emissive: '#6fb7ff', emissiveIntensity: 0.4 }));
  screenGlow.position.set(1.94, 1.08, -1.43);
  screenGlow.rotation.y = Math.PI + 0.45;
  const standM = cyl(0.03, 0.05, 0.3, '#222');
  standM.position.set(1.97, 0.9, -1.37);
  const kb = rbox(0.5, 0.03, 0.16, '#2c2c33', 0.01);
  kb.position.set(1.3, 0.8, -1.75);
  const c = at(chair('#ff8a3d'), 1.3, 0, -2.25, 0);
  const couchBase = rbox(2.2, 0.45, 0.9, '#4b6fa8', 0.08);
  couchBase.position.y = 0.3;
  const couchBack = rbox(2.2, 0.6, 0.25, '#4b6fa8', 0.08);
  couchBack.position.set(0, 0.75, -0.35);
  const armL = rbox(0.22, 0.55, 0.9, '#3f5f92', 0.06);
  armL.position.set(-1.1, 0.5, 0);
  const armR = armL.clone();
  armR.position.x = 1.1;
  const couch = at(group(couchBase, couchBack, armL, armR), -2.2, 0, -2.3);
  const shelf = rbox(1.6, 0.05, 0.3, '#8b6a52', 0.01);
  shelf.position.set(-2.2, 2.2, -2.85);
  for (let i = 0; i < 7; i++) {
    const b = box(0.08 + (i % 3) * 0.03, 0.3 + (i % 2) * 0.06, 0.22, ['#d35d4e', '#e2b86b', '#5ad1c9', '#7d6bb0'][i % 4]);
    b.position.set(-2.85 + i * 0.18, 2.4, -2.85);
    r.group.add(b);
  }
  const win = windowPane(1.4, 1.2);
  win.position.set(1.3, 2.4, -ROOM_D / 2 + 0.02);
  const l = lamp();
  l.position.set(-3.5, 0, -2.3);
  r.group.add(d, monitor, screenGlow, standM, kb, c, couch, shelf, win, l, rug(3.6, 2.4, '#c9734d'), at(plant(1.2), 3.4, 0, -2.4));
  r.lamps.push(l);
  r.windows.push(win);
  r.spots.work = { pos: [1.3, 0, -2.2], rotY: 0, pose: 'sitType' };
  r.spots.idle = { pos: [-2.2, 0.08, -2.15], rotY: 0, pose: 'lounge' };
}

function gym(r) {
  const deck = rbox(2.4, 0.18, 0.85, '#2a2a30', 0.05);
  deck.position.y = 0.12;
  const beltTex = canvasTexture(64, 256, (ctx, w, h) => {
    ctx.fillStyle = '#1b1b1f';
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#2e2e35';
    for (let y = 0; y < h; y += 16) ctx.fillRect(0, y, w, 6);
  });
  beltTex.wrapS = beltTex.wrapT = THREE.RepeatWrapping;
  const belt = new THREE.Mesh(new THREE.PlaneGeometry(2.1, 0.62), new THREE.MeshStandardMaterial({ map: beltTex, roughness: 0.9 }));
  belt.rotation.x = -Math.PI / 2;
  belt.rotation.z = Math.PI / 2;
  belt.position.y = 0.215;
  beltTex.repeat.set(1, 3);
  const postL = cyl(0.035, 0.035, 1.1, '#888');
  postL.position.set(1.05, 0.7, -0.38);
  const postR = postL.clone();
  postR.position.z = 0.38;
  const console_ = rbox(0.2, 0.25, 0.85, '#333', 0.04, {});
  console_.position.set(1.08, 1.28, 0);
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.6, 0.16), new THREE.MeshStandardMaterial({ color: '#7ed957', emissive: '#7ed957', emissiveIntensity: 0.5 }));
  screen.position.set(0.97, 1.3, 0);
  screen.rotation.y = -Math.PI / 2;
  const treadmill = at(group(deck, belt, postL, postR, console_, screen), -0.9, 0, -1.2);
  const mat1 = rbox(0.7, 0.02, 1.8, '#5ad1c9', 0.01);
  mat1.position.set(2.4, 0.02, -1.3);
  const rack = group();
  for (let i = 0; i < 4; i++) {
    const bar = cyl(0.025, 0.025, 0.35, '#777');
    bar.rotation.z = Math.PI / 2;
    const w1 = cyl(0.07 + i * 0.01, 0.07 + i * 0.01, 0.06, '#222');
    w1.rotation.z = Math.PI / 2;
    w1.position.x = -0.16;
    const w2 = w1.clone();
    w2.position.x = 0.16;
    const db = group(bar, w1, w2);
    db.position.set(0, 0.25 + i * 0.22, 0);
    rack.add(db);
  }
  const rackFrame = box(0.5, 1.1, 0.3, '#3a3a3a');
  rackFrame.position.y = 0.55;
  rackFrame.material = mat('#3a3a3a');
  const dumbbells = at(group(rackFrame, rack), 3.3, 0, -2.6);
  rack.position.z = 0.2;
  const win = windowPane(3.0, 1.6);
  win.position.set(-0.7, 2.3, -ROOM_D / 2 + 0.02);
  const l = lamp('#e8f4ff');
  l.position.set(-3.4, 0, -2.4);
  r.group.add(treadmill, mat1, dumbbells, win, l);
  r.lamps.push(l);
  r.windows.push(win);
  r.anim.push((dt, t, active, activity) => {
    if (active) beltTex.offset.y -= dt * (activity === 'workout' ? 2.6 : 1.3);
    screen.material.emissiveIntensity = active ? 0.9 : 0.15;
  });
  r.spots.walk = { pos: [-1.0, 0.22, -1.2], rotY: Math.PI / 2, pose: 'walk' };
  r.spots.workout = { pos: [-1.0, 0.22, -1.2], rotY: Math.PI / 2, pose: 'run' };
}

const WORDS = ['hola', 'bonjour', 'ciao', 'hallo', 'olá', 'merci', 'gracias', 'danke', 'arigatō', 'obrigado'];

function language(r) {
  const d = at(desk(1.5, '#9b7653'), 0, 0, -1.6);
  const laptopBase = rbox(0.5, 0.03, 0.34, '#c9ccd1', 0.01);
  laptopBase.position.set(0, 0.8, -1.5);
  const laptopLid = rbox(0.5, 0.33, 0.02, '#c9ccd1', 0.01);
  laptopLid.position.set(0, 0.96, -1.35);
  laptopLid.rotation.x = -0.25;
  const c = at(chair('#7ed957'), 0, 0, -2.25);
  const globe = sphere(0.22, '#4aa8ff', { roughness: 0.5 });
  globe.position.set(-0.55, 1.03, -1.7);
  const globeStand = cyl(0.03, 0.08, 0.2, '#8b6a52');
  globeStand.position.set(-0.55, 0.88, -1.7);
  const flags = group();
  const flagColors = ['#e94b3c', '#f2c94c', '#2d9cdb', '#27ae60', '#ffffff', '#9b51e0', '#f2994a'];
  for (let i = 0; i < 13; i++) {
    const tri = new THREE.Mesh(new THREE.ConeGeometry(0.16, 0.34, 3), mat(flagColors[i % flagColors.length]));
    tri.rotation.z = Math.PI;
    tri.position.set(-3.3 + i * 0.55, 3.35 - Math.sin((i / 12) * Math.PI) * 0.35, -ROOM_D / 2 + 0.12);
    flags.add(tri);
  }
  const board = rbox(2.4, 1.2, 0.05, '#2f4f3f', 0.02);
  board.position.set(2.2, 2.0, -ROOM_D / 2 + 0.05);
  const words = WORDS.map((w, i) => {
    const s = labelSprite(w, { color: '#20170f', bg: 'rgba(255,250,242,0.95)', worldHeight: 0.22 });
    s.userData.phase = i * 0.9;
    s.position.set(-1.8 + (i % 5) * 0.9, 1.7 + Math.floor(i / 5) * 0.45, -1.2);
    s.visible = false;
    r.group.add(s);
    return s;
  });
  const l = lamp();
  l.position.set(-3.4, 0, -2.3);
  r.group.add(d, laptopBase, laptopLid, c, globe, globeStand, flags, board, l, rug(2.6, 2, '#2d9cdb'), at(plant(0.9), 3.4, 0, -2.4));
  r.lamps.push(l);
  r.anim.push((dt, t, active) => {
    globe.rotation.y += dt * (active ? 0.8 : 0.1);
    words.forEach((s) => {
      s.visible = active;
      const p = t * 0.6 + s.userData.phase;
      s.position.y += Math.sin(p) * 0.002;
      s.material.opacity = 0.6 + 0.4 * Math.sin(p * 1.3) ** 2;
    });
  });
  r.spots.language = { pos: [0, 0, -2.2], rotY: 0, pose: 'sitStudy' };
}

function library(r) {
  const armBase = rbox(1.0, 0.45, 0.95, '#8f3b3b', 0.1);
  armBase.position.y = 0.3;
  const armBack = rbox(1.0, 0.75, 0.25, '#8f3b3b', 0.1);
  armBack.position.set(0, 0.8, -0.38);
  const armL = rbox(0.2, 0.45, 0.9, '#7a3030', 0.08);
  armL.position.set(-0.48, 0.6, 0);
  const armR = armL.clone();
  armR.position.x = 0.48;
  const armchair = at(group(armBase, armBack, armL, armR), -2.3, 0, -0.9, 0.45);
  const l = lamp('#ffcf8a');
  l.position.set(-3.4, 0, -1.6);
  const side = cyl(0.3, 0.3, 0.55, '#6b4b3a', 24);
  side.position.set(-1.4, 0.28, -1.5);
  const mug = cyl(0.05, 0.045, 0.1, '#f2ede6');
  mug.position.set(-1.35, 0.6, -1.45);
  const ladder = group();
  for (const sx of [-0.25, 0.25]) {
    const rail = box(0.05, 3.3, 0.05, '#8b6a52');
    rail.position.set(sx, 1.65, 0);
    ladder.add(rail);
  }
  for (let i = 0; i < 8; i++) {
    const rung = box(0.5, 0.04, 0.04, '#8b6a52');
    rung.position.y = 0.3 + i * 0.4;
    ladder.add(rung);
  }
  ladder.position.set(3.2, 0, -2.6);
  ladder.rotation.x = -0.12;
  // furniture lives in its own group so wallpaper mode can clear the view of the wall
  r.furniture = group(armchair, l, side, mug, ladder, rug(3, 2.4, '#5b3a2a'));
  r.group.add(r.furniture);
  r.lamps.push(l);
  r.spots.reading = { pos: [-2.3, 0.08, -0.85], rotY: 0.45, pose: 'sitRead' };
  r.bookWallAnchor = new THREE.Vector3(0, 0, -ROOM_D / 2 + 0.01);
}

function vision(r) {
  const cushion = cyl(0.42, 0.45, 0.14, '#c9a227', 24);
  cushion.position.set(-2.4, 0.07, 0.3);
  const easel = group();
  for (const [x, rz] of [[-0.3, 0.12], [0.3, -0.12]]) {
    const leg = box(0.05, 1.7, 0.05, '#8b6a52');
    leg.position.set(x, 0.85, 0);
    leg.rotation.z = rz;
    easel.add(leg);
  }
  const canvasBoard = box(0.9, 0.7, 0.03, '#fffaf2');
  canvasBoard.position.set(0, 1.25, 0.05);
  easel.add(canvasBoard);
  easel.position.set(3.2, 0, -1.6);
  easel.rotation.y = -0.5;
  const l = lamp('#ffd9a0');
  l.position.set(-3.5, 0, -2.5);
  r.group.add(cushion, easel, l, rug(3.4, 2.6, '#3f3a63'));
  r.lamps.push(l);
  r.spots.vision = { pos: [-2.0, 0, 0.6], rotY: Math.PI - 0.55, pose: 'envision' };
  r.boardAnchor = new THREE.Vector3(0, 0, -ROOM_D / 2 + 0.01);
  r.ghostAnchor = { pos: [2.1, 0, 1.3], rotY: -0.45 };
}

const BUILDERS = { bedroom, studio, gym, language, library, vision };

export function buildHouse(scene) {
  const rooms = {};
  for (const id of Object.keys(ROOM_DEFS)) {
    const origin = roomOrigin(id);
    const g = shell(id);
    g.position.copy(origin);
    const r = { id, name: ROOM_DEFS[id].name, group: g, origin, lamps: [], windows: [], anim: [], spots: {} };
    BUILDERS[id](r);
    scene.add(g);
    // aim a little right of centre: the side panel covers the right of the screen
    r.view = {
      pos: origin.clone().add(new THREE.Vector3(1.4, 2.4, 9.4)),
      target: origin.clone().add(new THREE.Vector3(1.4, 1.5, -0.8)),
    };
    rooms[id] = r;
  }

  // roof + chimney for the dollhouse silhouette
  const roofMat = mat('#7a3b2e', { roughness: 0.9 });
  const span = GAP * 3 + 0.4;
  const slab = box(span, 0.3, ROOM_D + 0.6, '#6d5646');
  slab.position.set(0, FLOOR_H * 2 + 0.15, 0);
  const roofL = new THREE.Mesh(new THREE.BoxGeometry(span + 0.6, 0.25, ROOM_D / 2 + 1.2), roofMat);
  roofL.position.set(0, FLOOR_H * 2 + 1.15, -ROOM_D / 4 - 0.25);
  roofL.rotation.x = 0.55;
  const roofR = roofL.clone();
  roofR.position.z = ROOM_D / 4 + 0.25;
  roofR.rotation.x = -0.55;
  const chimney = box(0.7, 1.6, 0.7, '#8a4a3a');
  chimney.position.set(GAP, FLOOR_H * 2 + 1.6, -1.2);
  roofL.castShadow = roofR.castShadow = true;
  scene.add(slab, roofL, roofR, chimney);
  const foundation = box(span, 0.4, ROOM_D + 0.6, '#57504a');
  foundation.position.set(0, -0.35, 0);
  scene.add(foundation);

  const overview = {
    pos: new THREE.Vector3(0, FLOOR_H, 31),
    target: new THREE.Vector3(0, FLOOR_H - 0.2, 0),
  };
  return { rooms, overview };
}

export function updateHouse(house, dt, t, activeRoom, activity, isNight) {
  for (const r of Object.values(house.rooms)) {
    const active = r.id === activeRoom;
    for (const fn of r.anim) fn(dt, t, active, activity);
    for (const l of r.lamps) {
      const target = isNight ? (active ? 9 : 3.2) : active ? 2.5 : 0;
      l.userData.light.intensity += (target - l.userData.light.intensity) * Math.min(1, dt * 3);
      l.userData.shade.material.emissiveIntensity = 0.2 + l.userData.light.intensity * 0.12;
    }
    for (const w of r.windows) {
      const glass = w.userData.glass.material;
      glass.color.set(isNight ? '#1d2550' : '#a9d4f5');
      glass.emissive.set(isNight ? '#27306a' : '#bfe2ff');
    }
  }
}
