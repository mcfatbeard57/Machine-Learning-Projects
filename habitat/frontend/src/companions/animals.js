import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

// Loads the animal models (scripts/fetch_models.sh puts them in /models) and normalises each to a
// height of 1 unit. If a model is missing, a hand-built low-poly stand-in is used instead.

// fit: 'height' scales the standing animals to 1 unit tall; the birds are in flight, so their
// length/wingspan is what reads as "size" and gets scaled to `size` instead.
const MODEL_FILES = {
  fox: { file: '/models/Fox.glb', yaw: 0.6, fit: 'height', size: 1, idleClip: 'Survey', happyClip: 'Walk', urgentClip: 'Run' },
  flamingo: { file: '/models/Flamingo.glb', yaw: 0.9, fit: 'length', size: 1.25 },
  parrot: { file: '/models/Parrot.glb', yaw: 0.9, fit: 'length', size: 0.95 },
  stork: { file: '/models/Stork.glb', yaw: -0.9, fit: 'length', size: 1.2 },
  horse: { file: '/models/Horse.glb', yaw: -0.7, fit: 'height', size: 1 },
};

const loader = new GLTFLoader();

function normalise(object, targetSize = 1, fit = 'height') {
  object.updateMatrixWorld(true);
  // precise: measure the posed/animated vertices (morph targets + skinning), not the bind pose,
  // which for the birds has the wings straight up and makes them come out tiny
  const bbox = new THREE.Box3().setFromObject(object, true);
  const size = bbox.getSize(new THREE.Vector3());
  const centre = bbox.getCenter(new THREE.Vector3());
  const measure = fit === 'length' ? Math.max(size.x, size.z) : size.y;
  const scale = targetSize / Math.max(measure, 1e-6);
  const wrapper = new THREE.Group();
  object.position.sub(new THREE.Vector3(centre.x, bbox.min.y, centre.z));
  const inner = new THREE.Group();
  inner.add(object);
  inner.scale.setScalar(scale);
  wrapper.add(inner);
  wrapper.userData.width = Math.max(size.x, size.z) * scale;
  return wrapper;
}

function m(color, opts = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.7, ...opts });
}

function mesh(geo, mat, x = 0, y = 0, z = 0) {
  const o = new THREE.Mesh(geo, mat);
  o.position.set(x, y, z);
  return o;
}

// ------------------------------------------------------------------ low-poly stand-ins
const STANDINS = {
  fox() {
    const g = new THREE.Group();
    const orange = m('#d9682b');
    const white = m('#f4efe9');
    const dark = m('#2b211c');
    const body = mesh(new THREE.CapsuleGeometry(0.17, 0.42, 6, 12), orange, 0, 0.42, 0);
    body.rotation.z = Math.PI / 2;
    const chest = mesh(new THREE.SphereGeometry(0.14, 12, 10), white, 0.3, 0.42, 0);
    const head = mesh(new THREE.SphereGeometry(0.15, 14, 12), orange, 0.45, 0.62, 0);
    const snout = mesh(new THREE.ConeGeometry(0.07, 0.2, 10), white, 0.62, 0.58, 0);
    snout.rotation.z = -Math.PI / 2;
    const nose = mesh(new THREE.SphereGeometry(0.025, 8, 6), dark, 0.72, 0.58, 0);
    const earL = mesh(new THREE.ConeGeometry(0.05, 0.14, 4), orange, 0.42, 0.8, 0.07);
    const earR = earL.clone();
    earR.position.z = -0.07;
    const tail = mesh(new THREE.CapsuleGeometry(0.08, 0.3, 6, 10), orange, -0.42, 0.5, 0);
    tail.rotation.z = -0.9;
    const tip = mesh(new THREE.SphereGeometry(0.075, 10, 8), white, -0.58, 0.64, 0);
    g.add(body, chest, head, snout, nose, earL, earR, tail, tip);
    for (const [x, z] of [[0.22, 0.08], [0.22, -0.08], [-0.2, 0.08], [-0.2, -0.08]]) {
      g.add(mesh(new THREE.CylinderGeometry(0.03, 0.025, 0.3, 8), dark, x, 0.15, z));
    }
    g.userData.tail = tail;
    return g;
  },
  flamingo() {
    const g = new THREE.Group();
    const pink = m('#f48fb1');
    const body = mesh(new THREE.SphereGeometry(0.2, 16, 12), pink, 0, 0.62, 0);
    body.scale.set(1.4, 0.8, 0.8);
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.2, 0.7, 0), new THREE.Vector3(0.28, 0.9, 0), new THREE.Vector3(0.18, 1.0, 0), new THREE.Vector3(0.26, 1.15, 0),
    ]);
    const neck = new THREE.Mesh(new THREE.TubeGeometry(curve, 20, 0.035, 8), pink);
    const head = mesh(new THREE.SphereGeometry(0.06, 12, 10), pink, 0.28, 1.17, 0);
    const beak = mesh(new THREE.ConeGeometry(0.03, 0.12, 8), m('#222'), 0.36, 1.13, 0);
    beak.rotation.z = -2.0;
    const legMat = m('#e57399');
    const leg = mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.5, 6), legMat, 0, 0.25, 0.03);
    const tucked = mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.22, 6), legMat, -0.04, 0.42, -0.04);
    tucked.rotation.z = 1.2;
    g.add(body, neck, head, beak, leg, tucked);
    return g;
  },
  parrot() {
    const g = new THREE.Group();
    const green = m('#2fae60');
    const body = mesh(new THREE.CapsuleGeometry(0.16, 0.3, 6, 12), green, 0, 0.42, 0);
    const head = mesh(new THREE.SphereGeometry(0.14, 14, 12), m('#e94b3c'), 0, 0.78, 0);
    const beak = mesh(new THREE.ConeGeometry(0.05, 0.13, 8), m('#f2c94c'), 0.13, 0.74, 0);
    beak.rotation.z = -1.9;
    const wing = mesh(new THREE.SphereGeometry(0.12, 10, 8), m('#2d9cdb'), -0.02, 0.45, 0.13);
    wing.scale.set(0.8, 1.5, 0.35);
    const wing2 = wing.clone();
    wing2.position.z = -0.13;
    const tail = mesh(new THREE.ConeGeometry(0.07, 0.35, 6), m('#2d9cdb'), -0.06, 0.12, 0);
    tail.rotation.z = Math.PI + 0.3;
    g.add(body, head, beak, wing, wing2, tail);
    return g;
  },
  stork() {
    const g = new THREE.Group();
    const white = m('#f5f5f0');
    const body = mesh(new THREE.SphereGeometry(0.2, 16, 12), white, 0, 0.58, 0);
    body.scale.set(1.5, 0.8, 0.8);
    const wingTip = mesh(new THREE.SphereGeometry(0.12, 10, 8), m('#1d1d1d'), -0.2, 0.55, 0);
    wingTip.scale.set(1.4, 0.6, 0.9);
    const neck = mesh(new THREE.CylinderGeometry(0.04, 0.05, 0.3, 8), white, 0.22, 0.82, 0);
    neck.rotation.z = -0.3;
    const head = mesh(new THREE.SphereGeometry(0.07, 12, 10), white, 0.28, 0.98, 0);
    const beak = mesh(new THREE.ConeGeometry(0.03, 0.28, 8), m('#e0482f'), 0.43, 0.94, 0);
    beak.rotation.z = -1.75;
    const legMat = m('#e0482f');
    g.add(body, wingTip, neck, head, beak);
    for (const z of [0.05, -0.05]) g.add(mesh(new THREE.CylinderGeometry(0.014, 0.014, 0.45, 6), legMat, 0, 0.23, z));
    return g;
  },
  horse() {
    const g = new THREE.Group();
    const brown = m('#7a4a2b');
    const dark = m('#3a2416');
    const body = mesh(new THREE.CapsuleGeometry(0.2, 0.55, 6, 12), brown, 0, 0.62, 0);
    body.rotation.z = Math.PI / 2;
    const neck = mesh(new THREE.CylinderGeometry(0.09, 0.14, 0.42, 10), brown, 0.42, 0.85, 0);
    neck.rotation.z = -0.7;
    const head = mesh(new THREE.BoxGeometry(0.32, 0.14, 0.14), brown, 0.62, 0.98, 0);
    head.rotation.z = -0.5;
    const mane = mesh(new THREE.BoxGeometry(0.06, 0.4, 0.05), dark, 0.36, 0.95, 0);
    mane.rotation.z = -0.7;
    const tail = mesh(new THREE.CylinderGeometry(0.03, 0.06, 0.45, 8), dark, -0.5, 0.55, 0);
    tail.rotation.z = 0.5;
    g.add(body, neck, head, mane, tail);
    for (const [x, z] of [[0.3, 0.1], [0.3, -0.1], [-0.3, 0.1], [-0.3, -0.1]]) {
      g.add(mesh(new THREE.CylinderGeometry(0.04, 0.035, 0.45, 8), brown, x, 0.22, z));
    }
    return g;
  },
};

export async function loadAnimal(kind) {
  const spec = MODEL_FILES[kind];
  try {
    const gltf = await loader.loadAsync(spec.file);
    const scene = gltf.scene;
    scene.traverse((o) => {
      if (o.isMesh) {
        o.frustumCulled = false; // morph/skinned bounds lie
        if (o.material) o.material.side = THREE.DoubleSide;
      }
    });
    const mixer = new THREE.AnimationMixer(scene);
    const clips = gltf.animations || [];
    const byName = (n) => clips.find((c) => c.name === n) || clips[0];
    const actions = {};
    for (const key of ['idleClip', 'happyClip', 'urgentClip']) {
      const clip = spec[key] ? byName(spec[key]) : clips[0];
      if (clip) actions[key] = mixer.clipAction(clip);
    }
    const first = actions.idleClip;
    if (first) {
      first.play();
      mixer.update(0.35); // pose it mid-animation before measuring
    }
    const obj = normalise(scene, spec.size, spec.fit);
    obj.rotation.y = spec.yaw;
    if (spec.fit === 'length') obj.position.y = 0.12; // birds hover a little above the dock line
    return { kind, object: obj, mixer, actions, current: first, real: true };
  } catch (err) {
    console.info(`[habitat] ${kind} model not found (${spec.file}); using stand-in`, err?.message || err);
    const obj = normalise(STANDINS[kind](), 1);
    obj.rotation.y = spec.yaw;
    return { kind, object: obj, mixer: null, actions: {}, current: null, real: false };
  }
}

export function setAnimalMood(animal, mood) {
  if (!animal.mixer) return;
  const want = mood === 'urgent' ? 'urgentClip' : mood === 'happy' || mood === 'proud' ? 'happyClip' : 'idleClip';
  const next = animal.actions[want] || animal.actions.idleClip;
  if (next && next !== animal.current) {
    next.reset().fadeIn(0.4).play();
    if (animal.current) animal.current.fadeOut(0.4);
    animal.current = next;
  }
}
