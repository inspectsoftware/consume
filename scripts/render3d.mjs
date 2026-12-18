import { chromium } from "playwright-core";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { existsSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const [modelArg, outArg, viewsArg = "8"] = process.argv.slice(2);
if (!modelArg || !outArg) {
  console.error("usage: node render3d.mjs <model> <outdir> [views]");
  process.exit(2);
}
const model = resolve(modelArg);
const out = resolve(outArg);
const views = Number(viewsArg);
const ext = extname(model).slice(1).toLowerCase();
const LOADERS = {
  glb: "GLTFLoader", gltf: "GLTFLoader", fbx: "FBXLoader", obj: "OBJLoader", stl: "STLLoader",
  ply: "PLYLoader", dae: "ColladaLoader", "3ds": "TDSLoader", "3mf": "3MFLoader", usdz: "USDLoader",
  usda: "USDLoader", usdc: "USDLoader", usd: "USDLoader", wrl: "VRMLLoader", vox: "VOXLoader", amf: "AMFLoader",
};
if (!LOADERS[ext]) {
  console.log(JSON.stringify({ ok: false, reason: `no three.js loader for .${ext}` }));
  process.exit(0);
}

const MIME = { js: "text/javascript", html: "text/html" };
const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage({ viewport: { width: 768, height: 768 } });
const threeRoot = join(here, "node_modules", "three");
const modelDir = dirname(model);
await page.route("http://consume.local/**", async (route) => {
  const path = decodeURIComponent(new URL(route.request().url()).pathname);
  const file = path.startsWith("/three/") ? join(threeRoot, path.slice(7)) : path.startsWith("/model/") ? join(modelDir, path.slice(7)) : null;
  if (!file || !existsSync(file)) return route.fulfill({ status: 404, body: "" });
  route.fulfill({ status: 200, body: await readFile(file), contentType: MIME[extname(file).slice(1)] ?? "application/octet-stream" });
});
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
await page.route("http://consume.local/index.html", (route) => route.fulfill({
  status: 200,
  contentType: "text/html",
  body: `<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><body style="margin:0;background:#2b2b2b">`,
}));
await page.goto("http://consume.local/index.html");

const result = await page.evaluate(async ({ loaderName, file, views }) => {
  const THREE = await import("three");
  const mod = await import(`three/addons/loaders/${loaderName}.js`);
  const Loader = Object.values(mod).find((v) => typeof v === "function" && /Loader$/.test(v.name));
  const loaded = await new Loader().loadAsync(`/model/${encodeURIComponent(file)}`);
  let root = loaded.scene ?? loaded;
  if (root.isBufferGeometry) {
    if (!root.attributes.normal) root.computeVertexNormals();
    root = new THREE.Mesh(root, new THREE.MeshStandardMaterial({ color: 0xb0b0b0, vertexColors: !!root.attributes.color }));
  }
  const animations = (loaded.animations ?? root.animations ?? []).map((a) => ({ name: a.name, seconds: +a.duration.toFixed(2), tracks: a.tracks.length }));
  let meshes = 0, vertices = 0, triangles = 0, bones = 0;
  const materials = new Set();
  root.traverse((o) => {
    if (o.isBone) bones++;
    if (!o.isMesh) return;
    meshes++;
    const g = o.geometry;
    vertices += g.attributes.position.count;
    triangles += g.index ? g.index.count / 3 : g.attributes.position.count / 3;
    for (const m of [o.material].flat()) materials.add(m.name || m.type);
  });
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(768, 768);
  document.body.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x2b2b2b);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x444444, 2.5));
  const sun = new THREE.DirectionalLight(0xffffff, 2);
  scene.add(sun);
  scene.add(root);
  const box = new THREE.Box3().setFromObject(root);
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const radius = Math.max(size.length() / 2, 1e-6);
  const camera = new THREE.PerspectiveCamera(35, 1, radius / 100, radius * 100);
  const dist = radius / Math.sin(THREE.MathUtils.degToRad(17.5)) * 1.05;
  const shots = [];
  const shoot = (angle, elevation) => {
    camera.position.set(
      center.x + dist * Math.cos(elevation) * Math.sin(angle),
      center.y + dist * Math.sin(elevation),
      center.z + dist * Math.cos(elevation) * Math.cos(angle),
    );
    camera.lookAt(center);
    sun.position.copy(camera.position);
    renderer.render(scene, camera);
    return renderer.domElement.toDataURL("image/png");
  };
  for (let i = 0; i < views; i++) shots.push(shoot((i / views) * Math.PI * 2, 0.35));
  shots.push(shoot(0, Math.PI / 2 - 0.01));
  root.traverse((o) => { if (o.isMesh) for (const m of [o.material].flat()) m.wireframe = true; });
  shots.push(shoot(Math.PI / 4, 0.35));
  return {
    stats: { meshes, vertices, triangles: Math.round(triangles), bones, materials: [...materials], animations,
      size: size.toArray().map((v) => +v.toFixed(4)), center: center.toArray().map((v) => +v.toFixed(4)) },
    shots,
  };
}, { loaderName: LOADERS[ext], file: model.slice(modelDir.length + 1), views }).catch((e) => ({ error: String(e) }));
await browser.close();

if (result.error) {
  console.log(JSON.stringify({ ok: false, reason: result.error, pageErrors: errors }));
  process.exit(0);
}
await mkdir(out, { recursive: true });
const names = [...Array(views).keys()].map((i) => `view-${String(i + 1).padStart(2, "0")}.png`).concat("top.png", "wireframe.png");
await Promise.all(result.shots.map((s, i) => writeFile(join(out, names[i]), Buffer.from(s.split(",")[1], "base64"))));
const report = { ok: true, stats: result.stats, images: names.map((n) => join(out, n)) };
await writeFile(join(out, "render.json"), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report));
