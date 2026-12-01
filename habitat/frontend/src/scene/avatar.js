import * as THREE from 'three';
import { rbox, sphere, capsule, box, mat } from './kit.js';

// A procedural "self" avatar: proportioned from your height, coloured from config/habitat.yaml.
// Joints are plain groups so every activity is just a function that sets rotations each frame.

const SEAT_H = 0.53;

function limbMaterial(color, ghost) {
  if (!ghost) return mat(color, { roughness: 0.65 });
  return new THREE.MeshStandardMaterial({
    color,
    emissive: color,
    emissiveIntensity: 0.6,
    transparent: true,
    opacity: 0.35,
    depthWrite: false,
  });
}

export class Avatar {
  constructor(look = {}, { ghost = false } = {}) {
    this.look = {
      skin: '#c98e6b',
      hair: '#2a1a12',
      shirt: '#3f6fd8',
      pants: '#2b2f3a',
      shoes: '#eeeeee',
      height: 1.75,
      ...look,
    };
    this.ghost = ghost;
    this.root = new THREE.Group();
    this.body = new THREE.Group();
    this.root.add(this.body);
    this.pose = 'stand';
    this.mood = { rested: 1, energy: 0.5, tired: false, streaks_done_today: 0 };
    this._build();
    this.scaleTarget = 1;
    this.scaleNow = 1;
    this.pending = null;
  }

  _build() {
    const L = this.look;
    const skin = limbMaterial(L.skin, this.ghost);
    const shirt = limbMaterial(L.shirt, this.ghost);
    const pants = limbMaterial(L.pants, this.ghost);
    const shoes = limbMaterial(L.shoes, this.ghost);
    const hair = limbMaterial(L.hair, this.ghost);

    this.hips = new THREE.Group();
    this.hips.position.y = 0.91;
    this.body.add(this.hips);
    const pelvis = rbox(0.32, 0.16, 0.2, pants, 0.07);
    pelvis.position.y = 0.02;
    this.hips.add(pelvis);

    this.spine = new THREE.Group();
    this.hips.add(this.spine);
    const torso = capsule(0.17, 0.32, shirt);
    torso.scale.set(1, 1, 0.72);
    torso.position.y = 0.3;
    this.spine.add(torso);
    this.chest = torso;

    this.neck = new THREE.Group();
    this.neck.position.y = 0.58;
    this.spine.add(this.neck);
    const neckMesh = capsule(0.05, 0.05, skin);
    neckMesh.position.y = 0.03;
    this.neck.add(neckMesh);
    this.head = new THREE.Group();
    this.head.position.y = 0.17;
    this.neck.add(this.head);
    const headMesh = sphere(0.125, skin, undefined, 24);
    headMesh.scale.set(0.92, 1.05, 0.98);
    this.head.add(headMesh);
    const hairCap = sphere(0.132, hair, undefined, 24);
    hairCap.scale.set(0.96, 0.82, 1.0);
    hairCap.position.set(0, 0.04, -0.018);
    this.head.add(hairCap);
    if (!this.ghost) {
      const eyeMat = mat('#1b1410', { roughness: 0.3 });
      for (const sx of [-1, 1]) {
        const eye = new THREE.Mesh(new THREE.SphereGeometry(0.016, 10, 8), eyeMat);
        eye.position.set(sx * 0.045, 0.005, 0.112);
        this.head.add(eye);
      }
      const nose = sphere(0.02, skin, undefined, 10);
      nose.position.set(0, -0.025, 0.122);
      this.head.add(nose);
    }

    const arm = (side) => {
      const shoulder = new THREE.Group();
      shoulder.position.set(side * 0.215, 0.5, 0);
      this.spine.add(shoulder);
      const upper = capsule(0.052, 0.2, shirt);
      upper.position.y = -0.14;
      shoulder.add(upper);
      const elbow = new THREE.Group();
      elbow.position.y = -0.29;
      shoulder.add(elbow);
      const fore = capsule(0.045, 0.19, skin);
      fore.position.y = -0.13;
      elbow.add(fore);
      const hand = sphere(0.05, skin, undefined, 12);
      hand.position.y = -0.28;
      elbow.add(hand);
      return { shoulder, elbow, hand };
    };
    const leg = (side) => {
      const hip = new THREE.Group();
      hip.position.set(side * 0.095, -0.02, 0);
      this.hips.add(hip);
      const thigh = capsule(0.075, 0.28, pants);
      thigh.position.y = -0.21;
      hip.add(thigh);
      const knee = new THREE.Group();
      knee.position.y = -0.43;
      hip.add(knee);
      const shin = capsule(0.062, 0.3, pants);
      shin.position.y = -0.2;
      knee.add(shin);
      const foot = rbox(0.11, 0.08, 0.25, shoes, 0.035);
      foot.position.set(0, -0.42, 0.05);
      knee.add(foot);
      return { hip, knee };
    };
    this.armL = arm(1);
    this.armR = arm(-1);
    this.legL = leg(1);
    this.legR = leg(-1);

    // book prop for reading
    this.book = new THREE.Group();
    const cover = box(0.3, 0.02, 0.22, '#b5483b');
    const pages = box(0.28, 0.025, 0.2, '#fbf6ec');
    pages.position.y = 0.02;
    this.book.add(cover, pages);
    this.book.position.set(0, 0.25, 0.34);
    this.book.rotation.x = -0.9;
    this.book.visible = false;
    this.spine.add(this.book);

    // streak aura: brighter the more streaks you've already banked today
    this.aura = new THREE.Mesh(
      new THREE.RingGeometry(0.38, 0.5, 48),
      new THREE.MeshBasicMaterial({ color: '#ffb347', transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false }),
    );
    this.aura.rotation.x = -Math.PI / 2;
    this.aura.position.y = 0.02;
    this.root.add(this.aura);

    if (this.ghost) {
      this.body.traverse((o) => {
        o.castShadow = false;
        o.receiveShadow = false;
      });
    }
    const s = (this.look.height || 1.75) / 1.78;
    this.body.scale.setScalar(s);
    this.baseScale = s;
  }

  // move with a little "poof" so changing rooms reads as a deliberate jump
  placeAt(worldPos, rotY, pose, immediate = false) {
    if (immediate) {
      this.root.position.copy(worldPos);
      this.root.rotation.y = rotY;
      this.pose = pose;
      return;
    }
    this.pending = { worldPos: worldPos.clone(), rotY, pose };
    this.scaleTarget = 0;
  }

  setMood(mood) {
    this.mood = { ...this.mood, ...(mood || {}) };
  }

  _reset() {
    for (const j of [this.spine, this.neck, this.head, this.armL.shoulder, this.armL.elbow, this.armR.shoulder, this.armR.elbow, this.legL.hip, this.legL.knee, this.legR.hip, this.legR.knee, this.body]) {
      j.rotation.set(0, 0, 0);
    }
    this.body.position.set(0, 0, 0);
    this.hips.position.set(0, 0.91, 0);
    this.book.visible = false;
    this.chest.scale.set(1, 1, 0.72);
  }

  _sit(lean = 0) {
    this.hips.position.y = SEAT_H + 0.06;
    this.hips.position.z = 0.05;
    // thighs angle down a touch so the feet reach the floor from a 0.53 m seat
    for (const leg of [this.legL, this.legR]) {
      leg.hip.rotation.x = -Math.PI / 2 + 0.3;
      leg.knee.rotation.x = Math.PI / 2 - 0.3;
    }
    this.spine.rotation.x = lean;
  }

  update(dt, t) {
    // poof transition
    if (this.pending && this.scaleNow < 0.02) {
      this.root.position.copy(this.pending.worldPos);
      this.root.rotation.y = this.pending.rotY;
      this.pose = this.pending.pose;
      this.pending = null;
      this.scaleTarget = 1;
    }
    this.scaleNow += (this.scaleTarget - this.scaleNow) * Math.min(1, dt * (this.scaleTarget ? 7 : 12));
    this.body.scale.setScalar(this.baseScale * Math.max(0.001, this.scaleNow));

    const tired = this.mood.tired || this.mood.rested < 0.82;
    const speed = tired ? 0.72 : 1;
    const tt = t * speed;
    this._reset();
    const slouch = tired ? 0.12 : 0;
    const A = this.armL;
    const B = this.armR;
    const breathe = 1 + Math.sin(tt * 1.6) * 0.015;
    this.chest.scale.set(1, breathe, 0.72 * breathe);

    switch (this.pose) {
      case 'walk':
      case 'run': {
        const run = this.pose === 'run';
        const w = run ? 9 : 5.2;
        const amp = run ? 0.75 : 0.45;
        const s = Math.sin(tt * w);
        this.legL.hip.rotation.x = s * amp;
        this.legR.hip.rotation.x = -s * amp;
        this.legL.knee.rotation.x = Math.max(0, Math.sin(tt * w - 1.2)) * (run ? 1.3 : 0.7);
        this.legR.knee.rotation.x = Math.max(0, Math.sin(tt * w + Math.PI - 1.2)) * (run ? 1.3 : 0.7);
        A.shoulder.rotation.x = -s * amp * 0.8;
        B.shoulder.rotation.x = s * amp * 0.8;
        A.elbow.rotation.x = run ? -1.3 : -0.25;
        B.elbow.rotation.x = run ? -1.3 : -0.25;
        this.hips.position.y = 0.91 + Math.abs(Math.cos(tt * w)) * (run ? 0.06 : 0.03);
        this.spine.rotation.x = (run ? 0.18 : 0.04) + slouch;
        break;
      }
      case 'sleep': {
        this.body.rotation.x = -Math.PI / 2;
        this.body.position.set(0, 0, 0.2);
        this.hips.position.y = 0.0;
        A.shoulder.rotation.z = 0.12;
        B.shoulder.rotation.z = -0.12;
        this.head.rotation.y = 0.35;
        this.chest.scale.set(1, 1 + Math.sin(tt * 0.9) * 0.03, 0.72 * (1 + Math.sin(tt * 0.9) * 0.05));
        break;
      }
      case 'sitType': {
        this._sit(0.06 + slouch);
        A.shoulder.rotation.x = -0.75;
        B.shoulder.rotation.x = -0.75;
        A.shoulder.rotation.z = -0.15;
        B.shoulder.rotation.z = 0.15;
        A.elbow.rotation.x = -0.95 + Math.sin(tt * 14) * 0.05;
        B.elbow.rotation.x = -0.95 + Math.sin(tt * 13 + 1) * 0.05;
        this.head.rotation.x = 0.12;
        this.head.rotation.y = 0.35 + Math.sin(tt * 0.5) * 0.06; // glancing at the side monitor
        break;
      }
      case 'sitStudy': {
        this._sit(0.12 + slouch);
        A.shoulder.rotation.x = -1.25; // chin on hand
        A.shoulder.rotation.z = -0.35;
        A.elbow.rotation.x = -2.0;
        B.shoulder.rotation.x = -0.7;
        B.elbow.rotation.x = -0.8;
        this.head.rotation.x = 0.18 + Math.sin(tt * 2.2) * 0.07;
        this.head.rotation.z = 0.12;
        break;
      }
      case 'sitRead': {
        this._sit(-0.08 + slouch);
        A.shoulder.rotation.x = -0.95;
        B.shoulder.rotation.x = -0.95;
        A.shoulder.rotation.z = -0.3;
        B.shoulder.rotation.z = 0.3;
        A.elbow.rotation.x = -1.05;
        B.elbow.rotation.x = -1.05;
        this.head.rotation.x = 0.38;
        this.book.visible = true;
        this.book.rotation.z = Math.sin(tt * 0.35) * 0.04;
        break;
      }
      case 'lounge': {
        this._sit(-0.28);
        A.shoulder.rotation.z = 0.55;
        B.shoulder.rotation.z = -0.55;
        A.elbow.rotation.x = -0.3;
        B.elbow.rotation.x = -0.3;
        this.legL.hip.rotation.y = 0.15;
        this.legR.hip.rotation.y = -0.15;
        this.head.rotation.y = Math.sin(tt * 0.3) * 0.5;
        break;
      }
      case 'envision': {
        const lift = 0.5 + 0.5 * Math.sin(tt * 0.45);
        A.shoulder.rotation.z = 0.25 + lift * 1.0;
        B.shoulder.rotation.z = -(0.25 + lift * 1.0);
        A.shoulder.rotation.x = -0.25;
        B.shoulder.rotation.x = -0.25;
        A.elbow.rotation.x = -0.2;
        B.elbow.rotation.x = -0.2;
        this.head.rotation.x = -0.18;
        this.spine.rotation.x = -0.05;
        break;
      }
      case 'hero': {
        A.shoulder.rotation.z = 0.15;
        B.shoulder.rotation.z = -2.6 - Math.sin(tt * 1.2) * 0.1; // one arm raised
        this.head.rotation.x = -0.1;
        this.hips.position.y = 0.91 + Math.sin(tt * 1.2) * 0.02;
        break;
      }
      default: {
        A.shoulder.rotation.z = 0.08;
        B.shoulder.rotation.z = -0.08;
        this.head.rotation.y = Math.sin(tt * 0.4) * 0.3;
        this.spine.rotation.x = slouch;
      }
    }
    // occasional yawn when short on sleep
    if (tired && this.pose !== 'sleep') {
      const yawn = Math.max(0, Math.sin(tt * 0.21) - 0.92) * 12;
      this.head.rotation.x -= yawn * 0.5;
    }

    const glow = Math.min(1, (this.mood.streaks_done_today || 0) / 4);
    this.aura.material.opacity = this.pose === 'sleep' ? 0 : glow * (0.45 + 0.25 * Math.sin(t * 2.4));
    this.aura.scale.setScalar(1 + 0.06 * Math.sin(t * 2.4));
  }
}
