import * as THREE from 'three';
import { Avatar } from './avatar.js';
import { box, canvasTexture, cyl, labelSprite, mat, redrawTexture, roundRect, sphere, wrapText } from './kit.js';

// Vision board: each goal is a framed picture whose colour fills in as you progress, with one tick per
// week of its 6- or 8-week window. A plant per goal grows seed -> sprout -> bloom -> harvest, and a
// translucent "future you" stands in the corner, brighter the more goals are on track.

const FRAME_W = 2.05;
const FRAME_H = 1.3;

function drawGoal(ctx, w, h, g) {
  // illustration, desaturated until you make progress
  const art = document.createElement('canvas');
  art.width = w;
  art.height = h;
  const a = art.getContext('2d');
  const sky = a.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0, '#ffe3b8');
  sky.addColorStop(1, g.color || '#ff8a3d');
  a.fillStyle = sky;
  a.fillRect(0, 0, w, h);
  a.fillStyle = '#fff6d6';
  a.beginPath();
  a.arc(w * 0.74, h * 0.36, h * 0.13, 0, Math.PI * 2);
  a.fill();
  const hills = ['rgba(40,70,60,0.55)', 'rgba(30,50,45,0.8)'];
  hills.forEach((c, i) => {
    a.fillStyle = c;
    a.beginPath();
    a.moveTo(0, h);
    for (let x = 0; x <= w; x += 8) a.lineTo(x, h * (0.68 + i * 0.1) + Math.sin(x / (60 + i * 30) + i) * h * 0.07);
    a.lineTo(w, h);
    a.closePath();
    a.fill();
  });
  // a path climbing toward the sun: how far along it you are
  a.strokeStyle = 'rgba(255,255,255,0.85)';
  a.lineWidth = 6;
  a.setLineDash([14, 10]);
  a.beginPath();
  a.moveTo(w * 0.06, h * 0.95);
  a.quadraticCurveTo(w * 0.45, h * 0.62, w * 0.72, h * 0.5);
  a.stroke();
  a.setLineDash([]);
  const p = Math.max(0, Math.min(1, g.progress));
  const px = w * 0.06 + (w * 0.66) * p;
  const py = h * 0.95 - (h * 0.45) * Math.sqrt(p);
  a.fillStyle = '#ffffff';
  a.beginPath();
  a.arc(px, py, 11, 0, Math.PI * 2);
  a.fill();

  ctx.save();
  ctx.filter = `saturate(${0.12 + 0.88 * p}) brightness(${0.75 + 0.25 * p})`;
  ctx.drawImage(art, 0, 0);
  ctx.restore();

  // text block
  ctx.fillStyle = 'rgba(15,10,20,0.62)';
  roundRect(ctx, 14, 14, w - 28, 112, 16);
  ctx.fill();
  ctx.fillStyle = '#fff';
  ctx.font = '700 34px system-ui, sans-serif';
  const lines = wrapText(ctx, g.title, w - 200);
  ctx.fillText(lines[0] + (lines.length > 1 ? '…' : ''), 30, 56);
  ctx.font = '500 22px system-ui, sans-serif';
  ctx.fillStyle = '#e9e0d6';
  const unit = g.unit === '%' ? '' : ` ${g.unit}`;
  const val = g.value == null ? '-' : Number(g.value).toLocaleString(undefined, { maximumFractionDigits: g.value < 20 ? 1 : 0 });
  ctx.fillText(`${val} / ${Number(g.target).toLocaleString()}${unit}  ·  ${g.days_left}d left`, 30, 96);
  ctx.font = '800 54px system-ui, sans-serif';
  ctx.textAlign = 'right';
  ctx.fillStyle = '#fff';
  ctx.fillText(`${Math.round(p * 100)}%`, w - 30, 80);
  ctx.textAlign = 'left';

  // week ticks (6 or 8 of them)
  const weeks = g.weeks_total;
  const elapsed = g.weeks_elapsed;
  const tw = (w - 60) / weeks;
  for (let i = 0; i < weeks; i++) {
    ctx.fillStyle = i < Math.floor(elapsed) ? '#ffffff' : i < elapsed ? 'rgba(255,255,255,0.6)' : 'rgba(255,255,255,0.18)';
    roundRect(ctx, 30 + i * tw, h - 46, tw - 8, 16, 8);
    ctx.fill();
  }
  ctx.font = '600 20px system-ui, sans-serif';
  ctx.fillStyle = '#fff';
  const status = g.phase === 'harvest' ? 'achieved' : g.on_track ? 'on track' : 'behind pace';
  ctx.fillText(`week ${Math.min(weeks, Math.floor(elapsed) + 1)} of ${weeks}  ·  ${status}  ·  projected ${Math.round(Math.min(1.5, g.projected_progress) * 100)}%`, 30, h - 58);
}

function plantFor(phase, color) {
  const g = new THREE.Group();
  const pot = cyl(0.16, 0.12, 0.24, '#c2673f');
  pot.position.y = 0.12;
  const soil = cyl(0.15, 0.15, 0.02, '#3b2a1e');
  soil.position.y = 0.24;
  g.add(pot, soil);
  const stemMat = mat('#4f9a52');
  const stage = { seed: 0, sprout: 1, bloom: 2, harvest: 3 }[phase] ?? 0;
  if (stage === 0) {
    const seed = sphere(0.04, '#8b6a52');
    seed.position.y = 0.27;
    g.add(seed);
    return g;
  }
  const height = [0, 0.25, 0.5, 0.7][stage];
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.02, height, 8), stemMat);
  stem.position.y = 0.25 + height / 2;
  g.add(stem);
  for (let i = 0; i < stage * 2; i++) {
    const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.06, 10, 8), stemMat);
    leaf.scale.set(1.6, 0.35, 0.8);
    leaf.position.set((i % 2 ? 1 : -1) * 0.07, 0.3 + (i / (stage * 2)) * height, 0);
    leaf.rotation.z = (i % 2 ? -1 : 1) * 0.5;
    g.add(leaf);
  }
  if (stage >= 2) {
    const flowerMat = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: stage === 3 ? 0.8 : 0.15 });
    const center = new THREE.Mesh(new THREE.SphereGeometry(stage === 3 ? 0.07 : 0.05, 12, 10), mat('#ffd166'));
    center.position.y = 0.25 + height + 0.02;
    g.add(center);
    const petals = stage === 3 ? 8 : 3;
    for (let i = 0; i < petals; i++) {
      const petal = new THREE.Mesh(new THREE.SphereGeometry(0.06, 10, 8), flowerMat);
      const a = (i / petals) * Math.PI * 2;
      petal.scale.set(1.1, 0.4, 0.6);
      petal.position.set(Math.cos(a) * 0.09, center.position.y, Math.sin(a) * 0.09);
      petal.rotation.y = -a;
      g.add(petal);
    }
    if (stage === 3) {
      const glow = new THREE.PointLight(color, 0.8, 1.6, 2);
      glow.position.y = center.position.y + 0.1;
      g.add(glow);
    }
  }
  return g;
}

export class VisionBoard {
  constructor(room, look) {
    this.room = room;
    this.group = new THREE.Group();
    this.group.position.copy(room.boardAnchor);
    room.group.add(this.group);
    const cork = box(7.4, 3.0, 0.08, '#9c7a54');
    cork.position.set(0, 2.25, 0.04);
    cork.material = mat('#9c7a54', { roughness: 1 });
    this.group.add(cork);
    const sill = box(7.4, 0.06, 0.4, '#5c4030');
    sill.position.set(0, 0.62, 0.22);
    const legL = box(0.06, 0.6, 0.36, '#5c4030');
    legL.position.set(-3.6, 0.3, 0.22);
    const legR = legL.clone();
    legR.position.x = 3.6;
    this.group.add(sill, legL, legR);
    this.frames = new THREE.Group();
    this.plants = new THREE.Group();
    this.group.add(this.frames, this.plants);
    this.header = labelSprite('Vision board', { worldHeight: 0.3, bg: 'rgba(20,15,30,0.75)' });
    this.header.position.set(0, 3.95, 0.2);
    this.group.add(this.header);

    this.ghost = new Avatar(look, { ghost: true });
    this.ghost.pose = 'hero';
    const ga = room.ghostAnchor;
    this.ghost.root.position.set(ga.pos[0], ga.pos[1], ga.pos[2]);
    this.ghost.root.rotation.y = ga.rotY;
    room.group.add(this.ghost.root);
    this.forecastSprite = null;
    this.sparkles = this._sparkles();
    room.group.add(this.sparkles);
    this.onTrack = 0;
  }

  _sparkles() {
    const n = 60;
    const geo = new THREE.BufferGeometry();
    const pos = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      pos[i * 3] = (Math.random() - 0.5) * 7;
      pos[i * 3 + 1] = 0.8 + Math.random() * 2.8;
      pos[i * 3 + 2] = -2.6 + Math.random() * 1.2;
    }
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    return new THREE.Points(geo, new THREE.PointsMaterial({ color: '#ffd166', size: 0.05, transparent: true, opacity: 0.0, depthWrite: false }));
  }

  setData(vision, forecast) {
    this.frames.clear();
    this.plants.clear();
    const goals = (vision.goals || []).filter((g) => g.status !== 'finished').slice(0, 6);
    const cols = 3;
    goals.forEach((g, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      const tex = canvasTexture(640, 400, (ctx, w, h) => drawGoal(ctx, w, h, g));
      const pic = new THREE.Mesh(new THREE.PlaneGeometry(FRAME_W, FRAME_H), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.6 }));
      const frameColor = g.phase === 'harvest' ? '#ffd166' : g.on_track ? '#c9a227' : '#7b8794';
      const frame = box(FRAME_W + 0.12, FRAME_H + 0.12, 0.06, new THREE.MeshStandardMaterial({ color: frameColor, metalness: 0.5, roughness: 0.35, emissive: frameColor, emissiveIntensity: g.phase === 'harvest' ? 0.5 : 0.04 }));
      const holder = new THREE.Group();
      holder.add(frame);
      pic.position.z = 0.035;
      holder.add(pic);
      const x = (col - (Math.min(cols, goals.length) - 1) / 2) * (FRAME_W + 0.3);
      const y = row === 0 ? 3.0 : 1.55;
      holder.position.set(x, goals.length <= 3 ? 2.25 : y, 0.12);
      holder.rotation.z = ((i * 37) % 7 - 3) * 0.006; // pinned by hand
      holder.userData.goal = g;
      this.frames.add(holder);
      const pin = sphere(0.04, g.color || '#ff5d8f');
      pin.position.set(x, holder.position.y + FRAME_H / 2 + 0.02, 0.2);
      this.frames.add(pin);

      const p = plantFor(g.phase, g.color || '#ff5d8f');
      p.position.set(-3.0 + (i + 0.5) * (6.0 / Math.max(1, goals.length)), 0.65, 0.25);
      this.plants.add(p);
    });

    this.onTrack = vision.on_track_ratio ?? 0;
    this.header.material.map.dispose();
    this.group.remove(this.header);
    this.header = labelSprite(`Vision board  ·  ${vision.summary}`, { worldHeight: 0.3, bg: 'rgba(20,15,30,0.75)' });
    this.header.position.set(0, 3.95, 0.2);
    this.group.add(this.header);

    if (this.forecastSprite) this.room.group.remove(this.forecastSprite);
    const f6 = forecast && forecast['6w'];
    if (f6) {
      const parts = [];
      if (f6.steps_avg) parts.push(`${(f6.steps_avg / 1000).toFixed(1)}k steps/day`);
      if (f6.sleep_avg_hours) parts.push(`${f6.sleep_avg_hours.toFixed(1)}h sleep`);
      if (f6.duolingo_streak) parts.push(`${f6.duolingo_streak}-day streak`);
      if (f6.pages_read) parts.push(`+${f6.pages_read} pages`);
      this.forecastSprite = labelSprite(`You in 6 weeks: ${parts.join(' · ') || 'keep going'}`, { worldHeight: 0.13, bg: 'rgba(60,40,90,0.85)', color: '#f3e8ff' });
      const ga = this.room.ghostAnchor;
      this.forecastSprite.position.set(ga.pos[0] - 0.3, 2.2, ga.pos[2] + 0.2);
      this.room.group.add(this.forecastSprite);
    }
  }

  update(dt, t, active) {
    this.ghost.update(dt, t);
    const strength = 0.25 + 0.75 * (this.onTrack || 0);
    this.ghost.body.traverse((o) => {
      if (o.isMesh && o.material.transparent) {
        o.material.opacity = 0.15 + 0.3 * strength + Math.sin(t * 1.5) * 0.04;
        o.material.emissiveIntensity = 0.3 + 0.7 * strength;
      }
    });
    this.sparkles.material.opacity = active ? 0.85 : 0.15;
    const arr = this.sparkles.geometry.attributes.position.array;
    for (let i = 1; i < arr.length; i += 3) {
      arr[i] += dt * 0.12;
      if (arr[i] > 3.7) arr[i] = 0.8;
    }
    this.sparkles.geometry.attributes.position.needsUpdate = true;
    this.frames.children.forEach((f, i) => {
      if (f.userData.goal && f.userData.goal.phase === 'harvest') f.position.z = 0.12 + Math.sin(t * 2 + i) * 0.01;
    });
  }
}
