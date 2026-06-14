import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

let renderer, scene, camera, controls, modelRoot, raf;

export function mountThree(host) {
  if (renderer) return;
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(window.devicePixelRatio);
  const resize = () => {
    const w = host.clientWidth, h = host.clientHeight;
    renderer.setSize(w, h);
    if (camera) {
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    }
  };
  host.appendChild(renderer.domElement);

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x1b1b1e);

  camera = new THREE.PerspectiveCamera(45, 1, 0.1, 10000);
  camera.position.set(180, 140, 220);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;

  const grid = new THREE.GridHelper(400, 40, 0x333333, 0x222222);
  scene.add(grid);
  const axes = new THREE.AxesHelper(50);
  scene.add(axes);

  const key = new THREE.DirectionalLight(0xffffff, 1.0);
  key.position.set(100, 200, 100);
  scene.add(key);
  scene.add(new THREE.AmbientLight(0xffffff, 0.4));

  modelRoot = new THREE.Group();
  scene.add(modelRoot);

  resize();
  new ResizeObserver(resize).observe(host);

  const loop = () => {
    raf = requestAnimationFrame(loop);
    controls.update();
    renderer.render(scene, camera);
  };
  loop();
}

export function disposeThree() {
  if (raf) cancelAnimationFrame(raf);
  renderer?.dispose();
  renderer = null;
}

function makeMesh(obj) {
  const p = obj.params || {};
  let geom;
  switch (obj.type) {
    case "box":
      geom = new THREE.BoxGeometry(p.w || 10, p.h || 10, p.d || 10); break;
    case "cylinder":
      geom = new THREE.CylinderGeometry(p.r || 5, p.r || 5, p.h || 10, 48); break;
    case "sphere":
      geom = new THREE.SphereGeometry(p.r || 5, 32, 24); break;
    case "cone":
      geom = new THREE.ConeGeometry(p.r || 5, p.h || 10, 48); break;
    case "torus":
      geom = new THREE.TorusGeometry(p.R || 10, p.r || 3, 16, 48);
      break;
    default:
      return null;
  }
  const mat = new THREE.MeshStandardMaterial({
    color: obj.color || "#888",
    roughness: 0.6, metalness: 0.1,
  });
  const mesh = new THREE.Mesh(geom, mat);
  // torus defaults to Z-axis; rotate to Y for consistency with backend
  if (obj.type === "torus") mesh.rotation.x = Math.PI / 2;
  const tr = obj.transform || {};
  const [px, py, pz] = tr.pos || [0, 0, 0];
  const [rx, ry, rz] = tr.rot || [0, 0, 0];
  const [sx, sy, sz] = tr.scale || [1, 1, 1];
  mesh.position.set(px, py, pz);
  mesh.rotation.x += THREE.MathUtils.degToRad(rx);
  mesh.rotation.y += THREE.MathUtils.degToRad(ry);
  mesh.rotation.z += THREE.MathUtils.degToRad(rz);
  mesh.scale.set(sx, sy, sz);

  // Add edge outlines so it looks CAD-ish.
  const edges = new THREE.EdgesGeometry(geom, 20);
  const line = new THREE.LineSegments(
    edges,
    new THREE.LineBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.5 })
  );
  mesh.add(line);

  return mesh;
}

export function updateThreeScene(sceneData) {
  if (!modelRoot) return;
  while (modelRoot.children.length) modelRoot.remove(modelRoot.children[0]);
  (sceneData.objects || []).forEach((o) => {
    const m = makeMesh(o);
    if (m) modelRoot.add(m);
  });
  // frame the model
  const box = new THREE.Box3().setFromObject(modelRoot);
  if (!box.isEmpty()) {
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    controls.target.copy(center);
    const dist = Math.max(size.x, size.y, size.z) * 2.2 + 50;
    camera.position.set(center.x + dist, center.y + dist * 0.8, center.z + dist);
    camera.updateProjectionMatrix();
  }
}
