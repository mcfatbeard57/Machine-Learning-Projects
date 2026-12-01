// Downloads the five animal models into frontend/public/models/ (or the folder given as argv[2]).
// Not committed to git: they're third-party assets (see Credits in the README).
// Any failed download just means that animal uses its built-in low-poly stand-in.
import { mkdir, stat, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const dest = process.argv[2] || join(here, '..', 'frontend', 'public', 'models');
const THREE_REV = 'r170';
const MODELS = {
  'Fox.glb': 'https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/Fox/glTF-Binary/Fox.glb',
  'Flamingo.glb': `https://raw.githubusercontent.com/mrdoob/three.js/${THREE_REV}/examples/models/gltf/Flamingo.glb`,
  'Parrot.glb': `https://raw.githubusercontent.com/mrdoob/three.js/${THREE_REV}/examples/models/gltf/Parrot.glb`,
  'Stork.glb': `https://raw.githubusercontent.com/mrdoob/three.js/${THREE_REV}/examples/models/gltf/Stork.glb`,
  'Horse.glb': `https://raw.githubusercontent.com/mrdoob/three.js/${THREE_REV}/examples/models/gltf/Horse.glb`,
};

await mkdir(dest, { recursive: true });
for (const [name, url] of Object.entries(MODELS)) {
  const file = join(dest, name);
  try {
    if ((await stat(file)).size > 0) {
      console.log(`have ${name}`);
      continue;
    }
  } catch { /* not downloaded yet */ }
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(60_000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const buf = Buffer.from(await res.arrayBuffer());
    if (buf.subarray(0, 4).toString() !== 'glTF') throw new Error('not a GLB file');
    await writeFile(file, buf);
    console.log(`got  ${name} (${(buf.length / 1024).toFixed(0)} KB)`);
  } catch (err) {
    console.log(`skip ${name}: ${err.message} - stand-in will be used`);
  }
}
