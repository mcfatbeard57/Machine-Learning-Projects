import * as THREE from 'three';
import { box, canvasTexture, redrawTexture, roundRect } from './kit.js';

// The reading wallpaper: every book you've read is a spine on the library wall.
//   thickness = pages you've read in it        height = how fast you read it vs your norm
//   the whole wall grows or shrinks with that month's reading speed (speed_factor)
// A month slider replays the last 12 months; "Save 4K wallpaper" renders it for your desktop.

const WALL_W = 7.6;
const WALL_H = 3.3;
const USABLE = WALL_W - 0.2;
const BASE_H = 0.4; // book height at your usual pace, before scaling
const MAX_BOOK_H = BASE_H * 1.2 * 1.3; // fastest book in the fastest month
const unitBox = new THREE.BoxGeometry(1, 1, 1);

function baseWidth(pages) {
  return Math.min(0.34, 0.035 + Math.sqrt(Math.max(0, pages)) * 0.012);
}

function spineTexture(book) {
  return canvasTexture(64, 320, (ctx, w, h) => {
    ctx.fillStyle = book.color;
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(255,255,255,0.18)';
    ctx.fillRect(0, 18, w, 5);
    ctx.fillRect(0, h - 23, w, 5);
    ctx.save();
    ctx.translate(w / 2 + 9, h / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = 'rgba(255,250,240,0.92)';
    ctx.font = '600 26px Georgia, serif';
    ctx.textAlign = 'center';
    let title = book.title || '';
    while (ctx.measureText(title).width > h - 60 && title.length > 4) title = `${title.slice(0, -2).trimEnd()}…`;
    ctx.fillText(title, 0, 0);
    ctx.restore();
  });
}

export class BookWall {
  constructor(room) {
    this.room = room;
    this.group = new THREE.Group();
    this.group.position.copy(room.bookWallAnchor);
    room.group.add(this.group);
    this.books = new Map(); // id -> {mesh, data, target:{x,y,w,h}}
    this.data = null;
    this.monthIndex = 11;
    this.factor = 1;
    this.factorNow = 1;
    this.shelves = 5;
    this.scale = 1;
    const back = box(WALL_W + 0.2, WALL_H + 0.1, 0.06, '#5a3d2b');
    back.position.set(0, WALL_H / 2 + 0.2, 0.03);
    back.castShadow = false;
    this.group.add(back);
    for (const sx of [-1, 1]) {
      const side = box(0.08, WALL_H + 0.1, 0.38, '#6b4630');
      side.position.set(sx * (WALL_W / 2 + 0.15), WALL_H / 2 + 0.2, 0.2);
      this.group.add(side);
    }
    this.planks = new THREE.Group();
    this.group.add(this.planks);
    this._buildPlanks(5);
    this.plaqueTex = canvasTexture(1024, 96, () => {});
    const plaque = new THREE.Mesh(new THREE.PlaneGeometry(WALL_W * 0.62, 0.34), new THREE.MeshBasicMaterial({ map: this.plaqueTex, transparent: true }));
    plaque.position.set(0, WALL_H + 0.42, 0.42);
    this.group.add(plaque);
    // a warm picture light so the wall reads even at noon
    const spot = new THREE.SpotLight('#ffe2b8', 14, 9, 0.75, 0.6, 1.1);
    spot.position.set(0, WALL_H + 0.5, 2.6);
    spot.target.position.set(0, WALL_H / 2, 0);
    this.group.add(spot, spot.target);
  }

  _buildPlanks(n) {
    this.planks.clear();
    this.shelves = n;
    const gap = WALL_H / n;
    for (let i = 0; i <= n; i++) {
      const plank = box(WALL_W + 0.3, 0.06, 0.36, '#7a5236');
      plank.position.set(0, 0.2 + i * gap, 0.2);
      this.planks.add(plank);
    }
  }

  // Pick shelf count + book scale so your whole library fills the wall, whatever its size.
  // Decided from the full library (not the month being viewed) so a replay shows the wall filling up.
  _fitGrid() {
    const months = this.months();
    if (!months.length) return;
    const last = months[months.length - 1].month;
    const total = [...this.books.values()].reduce((sum, e) => sum + baseWidth(this._pagesUpTo(e.data, last)) + 0.012, 0);
    let best = { n: 5, s: 1 };
    let bestS = -1;
    for (let n = 1; n <= 9; n++) {
      const byHeight = (WALL_H / n - 0.07) / MAX_BOOK_H;
      const byWidth = total > 0 ? (n * USABLE * 0.97) / total : 3;
      const sc = Math.min(byHeight, byWidth, 2.6);
      if (sc > bestS + 1e-6) {
        bestS = sc;
        best = { n, s: sc };
      }
    }
    this.scale = best.s;
    if (best.n !== this.shelves) this._buildPlanks(best.n);
  }

  setData(reading) {
    this.data = reading;
    const seen = new Set();
    for (const b of reading.books || []) {
      seen.add(b.id);
      if (!this.books.has(b.id)) {
        const color = new THREE.MeshStandardMaterial({ color: b.color, roughness: 0.75 });
        const spine = new THREE.MeshStandardMaterial({ map: spineTexture(b), roughness: 0.7 });
        // BoxGeometry face order: +x, -x, +y, -y, +z (spine, facing the room), -z
        const mesh = new THREE.Mesh(unitBox, [color, color, color, color, spine, color]);
        mesh.castShadow = true;
        mesh.scale.set(0.001, 0.001, 0.26);
        mesh.userData.book = b;
        this.group.add(mesh);
        this.books.set(b.id, { mesh, data: b, cur: { x: 0, y: 0.2, w: 0.001, h: 0.001 } });
      } else {
        this.books.get(b.id).data = b;
      }
    }
    for (const [id, entry] of this.books) {
      if (!seen.has(id)) {
        this.group.remove(entry.mesh);
        this.books.delete(id);
      }
    }
    this._fitGrid();
    this.setMonth((reading.monthly || []).length - 1);
  }

  months() {
    return (this.data && this.data.monthly) || [];
  }

  setMonth(index) {
    const monthly = this.months();
    if (!monthly.length) return;
    this.monthIndex = Math.max(0, Math.min(monthly.length - 1, index));
    const month = monthly[this.monthIndex];
    // a month with no measurable pace keeps the most recent known factor
    let factor = month.speed_factor || 1;
    if (!month.speed_pph) {
      const prev = monthly.slice(0, this.monthIndex + 1).reverse().find((m) => m.speed_pph);
      factor = prev ? prev.speed_factor : 1;
    }
    this.factor = Math.max(0.7, Math.min(1.3, factor)); // tallest book still clears the shelf above
    this._layout();
    this._plaque();
  }

  _pagesUpTo(book, monthKey) {
    let total = 0;
    for (const [k, v] of Object.entries(book.months || {})) if (k <= monthKey) total += v;
    // books started before the 12-month window are fully counted
    if (!Object.keys(book.months || {}).length) total = book.pages;
    return total;
  }

  _layout() {
    const monthKey = this.months()[this.monthIndex].month;
    const baseline = this.data.baseline_speed_pph || 40;
    const visible = [];
    for (const entry of this.books.values()) {
      const pages = this._pagesUpTo(entry.data, monthKey);
      if (pages <= 0) continue;
      const speedRel = entry.data.speed_pph ? entry.data.speed_pph / baseline : 1;
      visible.push({ entry, w: baseWidth(pages) * this.scale, h: BASE_H * this.scale * Math.max(0.75, Math.min(1.2, speedRel)) });
    }
    const gapY = WALL_H / this.shelves;
    const totalW = visible.reduce((sum, v) => sum + v.w + 0.012 * this.scale, 0);
    const squeeze = totalW > USABLE * this.shelves ? (USABLE * this.shelves) / totalW : 1;
    let shelf = 0;
    let x = -USABLE / 2;
    for (const entry of this.books.values()) entry.target = { x: entry.cur.x, y: entry.cur.y, w: 0.001, h: 0.001 };
    for (const v of visible) {
      const w = v.w * squeeze;
      if (x + w > USABLE / 2) {
        shelf += 1;
        x = -USABLE / 2;
      }
      if (shelf >= this.shelves) break;
      v.entry.target = { x: x + w / 2, y: 0.23 + shelf * gapY, w, h: v.h };
      x += w + 0.012 * this.scale * squeeze;
    }
    this.visibleCount = visible.length;
  }

  _plaque() {
    const monthly = this.months();
    const m = monthly[this.monthIndex];
    const label = new Date(`${m.month}-01T00:00:00`).toLocaleString(undefined, { month: 'long', year: 'numeric' });
    const totalPages = (this.data.books || []).reduce((s, b) => s + this._pagesUpTo(b, m.month), 0);
    const pct = Math.round((this.factor - 1) * 100);
    redrawTexture(this.plaqueTex, (ctx, w, h) => {
      ctx.fillStyle = '#1c140f';
      roundRect(ctx, 4, 4, w - 8, h - 8, 18);
      ctx.fill();
      ctx.strokeStyle = '#c9a227';
      ctx.lineWidth = 3;
      ctx.stroke();
      ctx.fillStyle = '#f3e3c4';
      ctx.font = '600 38px Georgia, serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      const pace = m.speed_pph ? `${Math.round(m.speed_pph)} pages/hour` : 'no pace yet';
      ctx.fillText(`${label}  ·  ${Math.round(totalPages).toLocaleString()} pages  ·  ${pace}  ·  wall ${pct >= 0 ? '+' : ''}${pct}%`, w / 2, h / 2 + 2);
    });
  }

  update(dt, t) {
    this.factorNow += (this.factor - this.factorNow) * Math.min(1, dt * 2.5);
    const breathe = 1 + Math.sin(t * 0.8) * 0.006;
    const k = Math.min(1, dt * 4);
    for (const entry of this.books.values()) {
      const tg = entry.target;
      if (!tg) continue;
      const c = entry.cur;
      c.x += (tg.x - c.x) * k;
      c.y += (tg.y - c.y) * k;
      c.w += (tg.w - c.w) * k;
      c.h += (tg.h - c.h) * k;
      const h = Math.max(0.001, c.h * this.factorNow * breathe);
      const depth = Math.min(0.3, 0.2 * Math.max(1, this.scale * 0.8));
      entry.mesh.scale.set(Math.max(0.001, c.w), h, depth);
      entry.mesh.position.set(c.x, c.y + h / 2, 0.06 + depth / 2);
      entry.mesh.visible = c.w > 0.004;
    }
  }

  wallpaperView() {
    const o = this.room.origin;
    const anchor = this.group.position;
    return {
      pos: new THREE.Vector3(o.x, o.y + 2.05, o.z + anchor.z + 6.0),
      target: new THREE.Vector3(o.x, o.y + 2.05, o.z + anchor.z),
    };
  }
}
