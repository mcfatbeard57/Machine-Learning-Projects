import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

// Small helpers for building furniture out of primitives, and canvas-drawn textures for text.

const matCache = new Map();

export function mat(color, opts = {}) {
  const key = `${color}|${JSON.stringify(opts)}`;
  if (!matCache.has(key)) {
    matCache.set(key, new THREE.MeshStandardMaterial({ color, roughness: 0.8, metalness: 0.05, ...opts }));
  }
  return matCache.get(key);
}

function shadowed(mesh) {
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

export function box(w, h, d, color, opts) {
  return shadowed(new THREE.Mesh(new THREE.BoxGeometry(w, h, d), typeof color === 'string' ? mat(color, opts) : color));
}

export function rbox(w, h, d, color, radius = 0.06, opts) {
  return shadowed(
    new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 3, Math.min(radius, w / 2, h / 2, d / 2)), typeof color === 'string' ? mat(color, opts) : color),
  );
}

export function cyl(rTop, rBottom, h, color, seg = 20, opts) {
  return shadowed(new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBottom, h, seg), typeof color === 'string' ? mat(color, opts) : color));
}

export function sphere(r, color, opts, seg = 20) {
  return shadowed(new THREE.Mesh(new THREE.SphereGeometry(r, seg, Math.max(8, seg * 0.75)), typeof color === 'string' ? mat(color, opts) : color));
}

export function capsule(r, len, color, opts) {
  return shadowed(new THREE.Mesh(new THREE.CapsuleGeometry(r, len, 6, 14), typeof color === 'string' ? mat(color, opts) : color));
}

export function at(obj, x, y, z, ry = 0) {
  obj.position.set(x, y, z);
  obj.rotation.y = ry;
  return obj;
}

export function group(...children) {
  const g = new THREE.Group();
  children.forEach((c) => c && g.add(c));
  return g;
}

// ------------------------------------------------------------------ canvas text
export function canvasTexture(width, height, draw) {
  const c = document.createElement('canvas');
  c.width = width;
  c.height = height;
  const ctx = c.getContext('2d');
  draw(ctx, width, height);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export function redrawTexture(tex, draw) {
  const c = tex.image;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, c.width, c.height);
  draw(ctx, c.width, c.height);
  tex.needsUpdate = true;
}

export function labelSprite(text, { color = '#fff', bg = 'rgba(0,0,0,0.55)', size = 64, worldHeight = 0.35, font = '700' } = {}) {
  const pad = size * 0.4;
  const measure = document.createElement('canvas').getContext('2d');
  measure.font = `${font} ${size}px system-ui, sans-serif`;
  const w = Math.ceil(measure.measureText(text).width + pad * 2);
  const h = Math.ceil(size * 1.5);
  const tex = canvasTexture(w, h, (ctx) => {
    ctx.fillStyle = bg;
    roundRect(ctx, 0, 0, w, h, h / 2);
    ctx.fill();
    ctx.font = `${font} ${size}px system-ui, sans-serif`;
    ctx.fillStyle = color;
    ctx.textBaseline = 'middle';
    ctx.fillText(text, pad, h / 2 + 2);
  });
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
  sprite.scale.set((worldHeight * w) / h, worldHeight, 1);
  return sprite;
}

export function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

export function wrapText(ctx, text, maxWidth) {
  const words = String(text).split(/\s+/);
  const lines = [];
  let line = '';
  for (const word of words) {
    const test = line ? `${line} ${word}` : word;
    if (ctx.measureText(test).width > maxWidth && line) {
      lines.push(line);
      line = word;
    } else line = test;
  }
  if (line) lines.push(line);
  return lines;
}

export function hashColor(str, s = 55, l = 50) {
  let h = 0;
  for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) >>> 0;
  return `hsl(${h % 360}, ${s}%, ${l}%)`;
}
