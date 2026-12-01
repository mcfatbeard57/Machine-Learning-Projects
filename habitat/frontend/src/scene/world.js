import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

// Renderer, camera, light rig, day/night sky and a smooth camera that flies between rooms.

export class World {
  constructor(container) {
    this.container = container;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: false });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#1b1626');
    this.scene.fog = new THREE.Fog('#1b1626', 40, 90);

    this.camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 200);
    this.camera.position.set(0, 6, 30);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.minDistance = 3;
    this.controls.maxDistance = 55;
    this.controls.maxPolarAngle = Math.PI * 0.56;
    this.controls.target.set(0, 4, 0);

    this.flyTo = null; // {pos, target}
    this.userHoldUntil = 0;
    this.controls.addEventListener('start', () => {
      this.flyTo = null;
      this.userHoldUntil = performance.now() + 25000;
    });

    this._buildLights();
    this._buildGround();

    this.updaters = new Set();
    this._last = performance.now();
    window.addEventListener('resize', () => this.resize());
  }

  _buildLights() {
    this.hemi = new THREE.HemisphereLight('#ffeeda', '#2a2238', 0.9);
    this.scene.add(this.hemi);
    this.sun = new THREE.DirectionalLight('#fff1dc', 1.6);
    this.sun.position.set(-14, 22, 18);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    const s = this.sun.shadow.camera;
    s.left = -18; s.right = 18; s.top = 16; s.bottom = -6; s.near = 1; s.far = 70;
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.02;
    this.sun.target.position.set(0, 3, 0);
    this.scene.add(this.sun, this.sun.target);
  }

  _buildGround() {
    const ground = new THREE.Mesh(
      new THREE.CircleGeometry(70, 64),
      new THREE.MeshStandardMaterial({ color: '#2b3a2c', roughness: 1 }),
    );
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.31;
    ground.receiveShadow = true;
    this.scene.add(ground);
    this.ground = ground;
  }

  // 0..24 local hour -> sky, sun and lamp mood
  setTimeOfDay(hour) {
    const day = Math.max(0, Math.min(1, (Math.sin(((hour - 6) / 24) * Math.PI * 2) + 0.25) / 1.05));
    const night = new THREE.Color('#141024');
    const dusk = new THREE.Color('#5a3a5e');
    const noon = new THREE.Color('#9cc6e8');
    const sky = day < 0.5 ? night.clone().lerp(dusk, day * 2) : dusk.clone().lerp(noon, (day - 0.5) * 2);
    this.scene.background.copy(sky);
    this.scene.fog.color.copy(sky);
    this.sun.intensity = 0.25 + 1.55 * day;
    this.hemi.intensity = 0.45 + 0.6 * day;
    this.ground.material.color.set(day > 0.3 ? '#3c5a3a' : '#1f2b22');
    this.isNight = day < 0.35;
    return this.isNight;
  }

  flyToView(pos, target, instant = false) {
    if (instant) {
      this.camera.position.copy(pos);
      this.controls.target.copy(target);
      this.flyTo = null;
      return;
    }
    this.flyTo = { pos: pos.clone(), target: target.clone() };
  }

  canAutoFollow() {
    return performance.now() > this.userHoldUntil;
  }

  onUpdate(fn) {
    this.updaters.add(fn);
    return () => this.updaters.delete(fn);
  }

  resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  start() {
    const loop = () => {
      const now = performance.now();
      const dt = Math.min(0.05, (now - this._last) / 1000);
      this._last = now;
      const t = now / 1000;
      if (this.flyTo) {
        const k = 1 - Math.pow(0.0025, dt);
        this.camera.position.lerp(this.flyTo.pos, k);
        this.controls.target.lerp(this.flyTo.target, k);
        if (this.camera.position.distanceTo(this.flyTo.pos) < 0.02) this.flyTo = null;
      }
      this.controls.update();
      for (const fn of this.updaters) fn(dt, t);
      this.renderer.render(this.scene, this.camera);
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }

  // Render the current scene from a given camera at a fixed size and return a PNG blob.
  async snapshot(camera, width, height) {
    const r = this.renderer;
    const prevSize = r.getSize(new THREE.Vector2());
    const prevRatio = r.getPixelRatio();
    r.setPixelRatio(1);
    r.setSize(width, height, false);
    const prevAspect = camera.aspect;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    r.render(this.scene, camera);
    const blob = await new Promise((resolve) => r.domElement.toBlob(resolve, 'image/png'));
    camera.aspect = prevAspect;
    camera.updateProjectionMatrix();
    r.setPixelRatio(prevRatio);
    r.setSize(prevSize.x, prevSize.y);
    return blob;
  }
}
