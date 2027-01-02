// Three.js live preview: parametric approximations of every generator plus
// a glTF loader for finished models from the gallery.
// NOTE: this is an instant browser preview. The final, high-detail model is
// produced by Blender in GitHub Actions from the same recipe.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { PRESETS } from "./params.js";

const V = (x, y, z) => new THREE.Vector3(x, y, z);

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function std(color, { rough = 0.75, metal = 0.0, emission = null, emissionStrength = 1, flat = false, opacity = 1 } = {}) {
  const m = new THREE.MeshStandardMaterial({
    color: new THREE.Color(color), roughness: rough, metalness: metal,
    flatShading: flat, transparent: opacity < 1, opacity,
    envMapIntensity: 0.85,
  });
  if (emission) { m.emission = new THREE.Color(emission); m.emissionIntensity = emissionStrength; }
  return m;
}

function mesh(geo, mat, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(geo, mat);
  m.position.set(x, y, z);
  m.castShadow = true; m.receiveShadow = false;
  return m;
}

const sphere = (r, seg) => new THREE.SphereGeometry(r, seg, Math.max(8, Math.round(seg * 0.75)));
const capsule = (r, len, seg) => new THREE.CapsuleGeometry(r, Math.max(len - r * 1.2, 0.01), 4, seg);
const cylBetween = (a, b, r1, r2, mat, seg = 10) => {
  const dir = V(0, 0, 0).subVectors(b, a);
  const len = dir.length();
  const m = mesh(new THREE.CylinderGeometry(r2, r1, len, seg), mat);
  m.position.copy(a).addScaledVector(dir, 0.5);
  m.quaternion.setFromUnitVectors(V(0, 1, 0), dir.clone().normalize());
  return m;
};

const CLIP_TIMING = {
  idle: [4, 1], walk: [2.4, 3], run: [2, 4], wave: [2.4, 3], jump: [1.5, 1],
  dance: [4, 4], sit: [3, 1], talk: [4, 2], drive: [2, 6], turntable: [6, 1],
  spin: [5, 1], float: [4, 1], sway: [4, 1],
};

export class ModelPreview {
  constructor(container) {
    this.container = container;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    this.camera = new THREE.PerspectiveCamera(40, 1, 0.05, 200);
    this.camera.position.set(2.4, 1.7, 3.4);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0.95, 0);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.55;
    this.controls.minDistance = 0.4;

    const hemi = new THREE.HemisphereLight(0xdfe8ff, 0x2a2118, 0.5);
    this.scene.add(hemi);
    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(3, 5, 4);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.left = -3; key.shadow.camera.right = 3;
    key.shadow.camera.top = 4; key.shadow.camera.bottom = -2;
    key.shadow.bias = -0.0004;
    this.scene.add(key);
    const rim = new THREE.DirectionalLight(0x9fd4ff, 0.5);
    rim.position.set(-4, 2.5, -3);
    this.scene.add(rim);

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(30, 30),
      new THREE.ShadowMaterial({ opacity: 0.22 })
    );
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    this.scene.add(ground);
    const grid = new THREE.GridHelper(8, 16, 0x3a4556, 0x232b36);
    grid.material.transparent = true;
    grid.material.opacity = 0.35;
    grid.position.y = 0.001;
    this.scene.add(grid);

    this.model = null;       // parametric root or glTF scene
    this.poseFn = null;      // parametric animation
    this.mixer = null;       // glTF animation
    this.actions = {};
    this.activeAction = null;
    this.mode = "param";
    this.clip = "idle";
    this.playing = true;
    this.wireframe = false;
    this.animTime = 0;
    this.clock = new THREE.Clock();
    this.loader = new GLTFLoader();
    // Draco-compressed GLBs (optional Blender-build output): decoder is
    // vendored locally so it also works offline.
    const draco = new DRACOLoader();
    draco.setDecoderPath("vendor/three/libs/draco/gltf/");
    this.loader.setDRACOLoader(draco);

    new ResizeObserver(() => this.resize()).observe(container);
    this.resize();
    this.renderer.setAnimationLoop(() => this.tick());
  }

  resize() {
    const w = this.container.clientWidth || 300;
    const h = this.container.clientHeight || 300;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  fitCamera(center, size) {
    const dir = V(0, 0, 0).subVectors(this.camera.position, this.controls.target);
    if (dir.lengthSq() < 1e-6) dir.set(0.65, 0.35, 1);
    dir.normalize();
    this.controls.target.copy(center);
    this.camera.position.copy(center).addScaledVector(dir, Math.max(size * 1.9, 0.6));
    this.controls.update();
  }

  disposeModel() {
    if (!this.model) return;
    this.scene.remove(this.model);
    this.model.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      const mats = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
      mats.forEach((m) => { for (const k of Object.keys(m)) { const v = m[k]; if (v && v.isTexture) v.dispose(); } m.dispose(); });
    });
    this.model = null; this.mixer = null; this.actions = {}; this.activeAction = null; this.poseFn = null;
  }

  applyWireframe() {
    if (!this.model) return;
    this.model.traverse((o) => {
      const mats = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
      mats.forEach((m) => { if ("wireframe" in m) m.wireframe = this.wireframe; });
    });
  }

  // ------------------------------------------------------------- parametric
  setParametric(generator, params, presetKey, seed = 42) {
    this.disposeModel();
    this.mode = "param";
    this.animTime = 0;
    const cfg = PRESETS[presetKey] || PRESETS.medium;
    let built;
    if (generator === "character") built = buildHumanoid(params, cfg, false);
    else if (generator === "robot") built = buildHumanoid(params, cfg, true);
    else if (generator === "creature") built = buildCreature(params, cfg, seed);
    else if (generator === "car") built = buildCar(params, cfg);
    else if (generator === "sword") built = buildSword(params, cfg);
    else if (generator === "tree") built = buildTree(params, cfg, seed);
    else if (generator === "shield") built = buildShield(params, cfg);
    else built = buildRock(params, cfg, seed);
    this.model = built.group;
    this.poseFn = built.pose;
    this.poseFn.clip = this.clip;
    this.scene.add(this.model);
    this.applyWireframe();
    this.fitCamera(V(0, built.centerY, 0), built.size);
    this.poseFn(0);
  }

  // -------------------------------------------------------------------- GLB
  async loadGLB(url) {
    this.disposeModel();
    this.mode = "glb";
    const gltf = await this.loader.loadAsync(url);
    this.model = gltf.scene;
    this.model.traverse((o) => { if (o.isMesh) { o.castShadow = true; } });
    this.scene.add(this.model);
    this.mixer = new THREE.AnimationMixer(this.model);
    this.actions = {};
    for (const clip of gltf.animations || []) {
      const action = this.mixer.clipAction(clip);
      this.actions[clip.name] = action;
    }
    const box = new THREE.Box3().setFromObject(this.model);
    const center = box.getCenter(V(0, 0, 0));
    const size = box.getSize(V(0, 0, 0)).length();
    if (isFinite(size) && size > 0) this.fitCamera(center, size);
    this.applyWireframe();
    const names = Object.keys(this.actions);
    if (names.length) this.setClip(names.includes(this.clip) ? this.clip : names[0]);
    return names;
  }

  setClip(clip) {
    this.clip = clip;
    if (this.mode === "glb" && this.mixer) {
      if (this.activeAction) this.activeAction.stop();
      const action = this.actions[clip];
      if (action) { action.reset().fadeIn(0.15).play(); this.activeAction = action; }
    }
    if (this.poseFn) { this.poseFn.clip = clip; this.poseFn(0); }
  }

  fitToModel() {
    const box = new THREE.Box3().setFromObject(this.model);
    const center = box.getCenter(V(0, 0, 0));
    const size = box.getSize(V(0, 0, 0)).length();
    if (isFinite(size) && size > 0) this.fitCamera(center, size);
  }

  // Snapshot the current viewport as a small JPEG thumbnail (local gallery).
  // Renders synchronously first so the drawing buffer is valid.
  captureThumbnail(maxWidth = 320) {
    try {
      this.renderer.render(this.scene, this.camera);
      const src = this.renderer.domElement;
      if (!src.width || !src.height) return null;
      const scale = Math.min(1, maxWidth / src.width);
      const t = document.createElement("canvas");
      t.width = Math.max(1, Math.round(src.width * scale));
      t.height = Math.max(1, Math.round(src.height * scale));
      const ctx = t.getContext("2d");
      ctx.fillStyle = "#11161d";
      ctx.fillRect(0, 0, t.width, t.height);
      ctx.drawImage(src, 0, 0, t.width, t.height);
      return t.toDataURL("image/jpeg", 0.72);
    } catch {
      return null;
    }
  }

  // Load a user's own OBJ model from their device (offline resource).
  async loadOBJ(url) {
    this.disposeModel();
    this.mode = "glb";
    const obj = await new OBJLoader().loadAsync(url);
    this.model = obj;
    this.model.traverse((o) => { if (o.isMesh) { o.castShadow = true; } });
    this.scene.add(this.model);
    this.mixer = null; this.actions = {}; this.activeAction = null;
    this.fitToModel();
    this.applyWireframe();
    return [];
  }

  // Bake the parametric pose function into a real AnimationClip by sampling
  // every node's local transform over one loop. The exporter resolves track
  // nodes by uuid (PropertyBinding.findNode), so tracks are named "<uuid>.position" etc.
  bakeClip() {
    const [dur] = CLIP_TIMING[this.clip] || [4, 1];
    const fps = 30;
    const frames = Math.max(8, Math.round(dur * fps));
    const objs = [];
    this.model.traverse((o) => objs.push(o));
    const data = new Map(objs.map((o) => [o, { p: [], q: [], s: [], scaled: false }]));
    const record = () => {
      for (const o of objs) {
        const d = data.get(o);
        d.p.push(o.position.x, o.position.y, o.position.z);
        d.q.push(o.quaternion.x, o.quaternion.y, o.quaternion.z, o.quaternion.w);
        d.s.push(o.scale.x, o.scale.y, o.scale.z);
        if (o.scale.x !== 1 || o.scale.y !== 1 || o.scale.z !== 1) d.scaled = true;
      }
    };
    if (this.poseFn) this.poseFn.clip = this.clip;
    for (let f = 0; f < frames; f++) {
      this.poseFn(f / frames);
      record();
    }
    this.poseFn(0); // loop-closure key at t = dur
    record();
    this.poseFn(0);
    const times = new Float32Array(frames + 1);
    for (let i = 0; i <= frames; i++) times[i] = i / fps;
    const tracks = [];
    for (const o of objs) {
      const d = data.get(o);
      tracks.push(new THREE.VectorKeyframeTrack(`${o.uuid}.position`, times, new Float32Array(d.p)));
      tracks.push(new THREE.QuaternionKeyframeTrack(`${o.uuid}.quaternion`, times, new Float32Array(d.q)));
      if (d.scaled) tracks.push(new THREE.VectorKeyframeTrack(`${o.uuid}.scale`, times, new Float32Array(d.s)));
    }
    return new THREE.AnimationClip(this.clip || "idle", frames / fps, tracks);
  }

  // Export whatever is currently shown (parametric build, GLB, or imported
  // model) to a binary GLB Blob — entirely on-device, no server/Actions.
  async exportGLBBlob() {
    if (!this.model) throw new Error("Nothing to export yet.");
    let animations = [];
    if (this.mode === "param" && this.poseFn) animations = [this.bakeClip()];
    else if (this.mixer) animations = Object.values(this.actions).map((a) => a.getClip());
    const exporter = new GLTFExporter();
    const out = await exporter.parseAsync(this.model, { binary: true, animations, trs: true });
    if (out instanceof ArrayBuffer) return new Blob([out], { type: "model/gltf-binary" });
    return new Blob([JSON.stringify(out)], { type: "model/gltf+json" });
  }

  setPlaying(playing) { this.playing = playing; }
  setWireframe(w) { this.wireframe = w; this.applyWireframe(); }
  setAutoRotate(r) { this.controls.autoRotate = r; this.controls.autoRotateSpeed = 1.4; }

  tick() {
    const dt = Math.min(this.clock.getDelta(), 0.05);
    if (this.playing) {
      this.animTime += dt;
      if (this.mode === "param" && this.poseFn) {
        const [dur] = CLIP_TIMING[this.clip] || [4, 1];
        this.poseFn((this.animTime % dur) / dur);
      } else if (this.mode === "glb" && this.mixer) {
        this.mixer.update(dt);
      }
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }
}

// ===========================================================================
// Humanoid / robot (shared rig)
// ===========================================================================
function buildHumanoid(p, cfg, robot) {
  const seg = cfg.radial;
  const H = p.height || 1.75;
  const muscle = p.muscle ?? 0.45;
  const weight = p.body_weight ?? 0.35;
  const bulk = p.bulk ?? 0.5;
  const legRatio = robot ? (p.leg_style === "digitigrade" ? 0.54 : 0.5) : (p.leg_ratio ?? 0.48);
  const hipY = H * legRatio;
  const shoulderY = H * 0.80;
  const headRz = H * 0.072 * (p.head_size || 1);
  const headCy = H - headRz * 0.98;
  const neckBaseY = H * 0.815;
  const shoulderX = robot ? H * (0.13 + bulk * 0.03) : H * 0.115 * (p.shoulder_width || 1);
  const hipX = robot ? H * 0.062 : H * 0.048 * (p.hip_width || 0.95);
  const upperR = robot ? H * (0.038 + bulk * 0.014) : H * (0.030 + muscle * 0.013 + weight * 0.006);
  const foreR = upperR * 0.8;
  const thighR = robot ? H * (0.052 + bulk * 0.016) : H * (0.044 + muscle * 0.014 + weight * 0.010);
  const upperLen = H * 0.165, foreLen = H * 0.145, handLen = H * 0.095;
  const legLen = hipY - H * 0.045;
  const thighLen = legLen * 0.52, shinLen = legLen - thighLen;

  const skinM = robot ? std(p.primary_color, { rough: 0.38, metal: 0.85 }) : std(p.skin_tone, { rough: 0.6 });
  const darkM = std("#2c3138", { rough: 0.5, metal: 0.7 });
  const accentM = std(robot ? p.accent_color : p.shoe_color, { rough: 0.45, metal: robot ? 0.4 : 0.1 });
  const topM = robot ? skinM : std(p.top_color, { rough: 0.75 });
  const bottomM = robot ? skinM : std(p.bottom_color, { rough: 0.8 });
  const shoeM = robot ? darkM : std(p.shoe_color, { rough: 0.5 });
  const leatherM = std("#6b4423", { rough: 0.6 });
  const goldM = std("#c9a227", { rough: 0.32, metal: 0.85 });
  const hairM = std(p.hair_color, { rough: 0.55 });
  const metalM = std(p.top_color, { rough: 0.32, metal: 0.92 });

  const outfit = p.outfit || "casual";
  const torsoM = robot ? skinM : outfit === "armor" ? metalM : topM;

  const root = new THREE.Group();
  const hips = new THREE.Group(); hips.position.set(0, hipY, 0); root.add(hips);
  const spine = new THREE.Group(); spine.position.y = H * 0.09; hips.add(spine);
  const chest = new THREE.Group(); chest.position.y = H * 0.66 - (hipY + H * 0.09); spine.add(chest);
  const neck = new THREE.Group(); neck.position.y = neckBaseY - H * 0.66; chest.add(neck);
  const headJointY = headCy - headRz * 0.55;
  const head = new THREE.Group(); head.position.y = headJointY - neckBaseY; neck.add(head);
  const hc = headCy - headJointY; // head centre inside head group

  // Torso + pelvis
  if (robot) {
    const torsoMesh = mesh(new RoundedBoxGeometry(H * 0.24 * (0.9 + bulk * 0.3), H * 0.36, H * 0.17, 3, H * 0.03), skinM, 0, (hipY + shoulderY) / 2 - hipY, 0);
    hips.add(torsoMesh);
    const pelvis = mesh(new RoundedBoxGeometry(H * 0.2, H * 0.11, H * 0.14, 3, H * 0.03), darkM, 0, -H * 0.01, 0);
    hips.add(pelvis);
    const plate = mesh(new RoundedBoxGeometry(torsoMesh.geometry.parameters.width * 0.55, H * 0.17, H * 0.026, 2, H * 0.01), accentM, 0, H * 0.70 - hipY, H * 0.096);
    hips.add(plate);
    const core = mesh(new THREE.CylinderGeometry(H * 0.032, H * 0.032, H * 0.02, 20), std(p.glow_color, { emission: p.glow_color, emissionStrength: 2.4, rough: 0.3 }), 0, H * 0.72 - hipY, H * 0.115);
    core.rotation.x = Math.PI / 2; hips.add(core);
    if ((p.backpack || "box") === "box") {
      const pack = mesh(new RoundedBoxGeometry(H * 0.18, H * 0.26, H * 0.06, 2, H * 0.015), darkM, 0, H * 0.70 - hipY, -H * 0.115);
      hips.add(pack);
    } else if (p.backpack === "tanks") {
      for (const sx of [-1, 1]) {
        const tank = mesh(new THREE.CylinderGeometry(H * 0.046, H * 0.046, H * 0.28, Math.max(Math.floor(seg / 2) + 6, 12)), skinM, sx * H * 0.055, H * 0.70 - hipY, -H * 0.125);
        hips.add(tank);
        hips.add(mesh(sphere(H * 0.047, 12), accentM, sx * H * 0.055, H * 0.845 - hipY, -H * 0.125));
      }
    }
  } else {
    const waistRx = H * 0.082 * (1 + weight * 0.35);
    const chestRx = H * 0.096 * (p.shoulder_width || 1) * (0.92 + muscle * 0.22);
    const torso = mesh(capsule((waistRx + chestRx) / 2, shoulderY - hipY + H * 0.04, seg), torsoM, 0, (shoulderY - hipY) / 2 + H * 0.01, 0);
    torso.scale.z = 0.68;
    hips.add(torso);
    const chestBall = mesh(sphere(chestRx, seg), torsoM, 0, shoulderY - hipY - H * 0.03, 0);
    chestBall.scale.set(1, 0.85, 0.68);
    hips.add(chestBall);
    const pelvis = mesh(sphere(hipX + thighR * 0.8, seg), outfit === "dress" ? skinM : bottomM, 0, -H * 0.005, 0);
    pelvis.scale.set(1, 0.72, 0.72);
    hips.add(pelvis);
    if (outfit === "fantasy" || outfit === "rogue" || outfit === "mage") {
      const belt = mesh(new THREE.TorusGeometry(H * 0.088, H * 0.014, 8, seg * 2), outfit === "mage" ? goldM : leatherM, 0, H * 0.10, 0);
      belt.rotation.x = Math.PI / 2; belt.scale.set(1.15, 0.78, 1);
      hips.add(belt);
      hips.add(mesh(new THREE.BoxGeometry(H * 0.036, H * 0.026, H * 0.012),
        std("#c9a227", { rough: 0.3, metal: 0.9 }), 0, H * 0.09, H * 0.070));
    }
    if (outfit === "mage") {
      const robeH = H * 0.50;
      const robeM = std(p.top_color, { rough: 0.8 });
      robeM.side = THREE.DoubleSide;
      const robe = mesh(new THREE.CylinderGeometry(H * 0.105, H * 0.168, robeH, seg, 1, true), robeM, 0, -H * 0.17, 0);
      robe.scale.z = 0.82;
      hips.add(robe);
    }
    if (outfit === "rogue") {
      // Cape: open-front shell behind the torso, flaring to the hem.
      const capeH = H * 0.55;
      const capeM = std(p.bottom_color, { rough: 0.85 });
      capeM.side = THREE.DoubleSide;
      const cape = mesh(new THREE.CylinderGeometry(H * 0.118, H * 0.165, capeH, seg, 1, true, Math.PI - 2.19, 4.38),
        capeM, 0, (shoulderY - hipY) - capeH / 2 + H * 0.03, -H * 0.018);
      cape.scale.z = 0.78;
      hips.add(cape);
      // Shoulder mantle + gold clasp
      const mantle = mesh(sphere(H * 0.105, seg), bottomM, 0, shoulderY - hipY + H * 0.012, -H * 0.006);
      mantle.scale.set(1.3, 0.45, 0.95);
      hips.add(mantle);
      hips.add(mesh(sphere(H * 0.019, 12), std("#c9a227", { rough: 0.3, metal: 0.9 }), 0, shoulderY - hipY - H * 0.045, H * 0.088));
    }
    if (outfit === "dress") {
      const skirtH = H * 0.30;
      const skirt = mesh(new THREE.CylinderGeometry(H * 0.09, H * 0.24, skirtH, seg, 1, true),
        std(p.top_color, { rough: 0.7 }), 0, -skirtH / 2 + H * 0.04, 0);
      skirt.material.side = THREE.DoubleSide;
      hips.add(skirt);
    }
    if (outfit === "scifi") {
      const pack = mesh(new RoundedBoxGeometry(H * 0.16, H * 0.24, H * 0.055, 2, H * 0.01), bottomM, 0, H * 0.22, -H * 0.085);
      hips.add(pack);
      const light = mesh(new THREE.CylinderGeometry(H * 0.02, H * 0.02, H * 0.012, 16),
        std(p.shoe_color, { emission: p.shoe_color, emissionStrength: 2, rough: 0.3 }), 0, H * 0.23, H * 0.092);
      light.rotation.x = Math.PI / 2;
      hips.add(light);
    }
  }

  // Head details
  const hrx = (p.head_size || 1) * H * 0.066, hry = (p.head_size || 1) * H * 0.072;
  if (robot) {
    if (p.head_style === "box") {
      const hm = mesh(new RoundedBoxGeometry(H * 0.16, H * 0.15, H * 0.15, 3, H * 0.03), skinM, 0, hc, 0);
      head.add(hm);
    } else {
      const hm = mesh(sphere(H * 0.085, seg), skinM, 0, hc, 0);
      hm.scale.set(0.95, 1.05, 0.92);
      head.add(hm);
    }
    const visor = mesh(new RoundedBoxGeometry(H * 0.11, H * 0.032, H * 0.02, 2, H * 0.008),
      std(p.glow_color, { emission: p.glow_color, emissionStrength: 2.6, rough: 0.3 }), 0, hc + H * 0.008, H * 0.072);
    head.add(visor);
    for (const s of [1, -1]) {
      const disc = mesh(new THREE.CylinderGeometry(H * 0.026, H * 0.026, H * 0.018, 16), accentM, s * H * 0.082, hc, 0);
      disc.rotation.z = Math.PI / 2;
      head.add(disc);
    }
    if ((p.antenna ?? 0) > 0.03) {
      const ah = H * (0.03 + p.antenna * 0.1);
      head.add(cylBetween(V(H * 0.03, hc + H * 0.08, 0), V(H * 0.045, hc + H * 0.08 + ah, 0), H * 0.007, H * 0.005, darkM, 8));
      head.add(mesh(sphere(H * 0.016, 12), std(p.glow_color, { emission: p.glow_color, emissionStrength: 2.4 }), H * 0.045, hc + H * 0.09 + ah, 0));
    }
  } else {
    const neckMesh = mesh(new THREE.CylinderGeometry(H * 0.030, H * 0.034, H * 0.09, seg), skinM, 0, neckBaseY - H * 0.66 + H * 0.02, 0);
    chest.add(neckMesh);
    const skull = mesh(sphere(1, Math.max(seg + 4, 18)), skinM, 0, hc, 0);
    skull.scale.set(hrx, headRz, hry);
    const jawW = p.jaw_width || 1;
    if (Math.abs(jawW - 1) > 0.001) {
      const jawSS = (x) => { const c = Math.min(1, Math.max(0, x)); return c * c * (3 - 2 * c); };
      const pos = skull.geometry.attributes.position;
      for (let i = 0; i < pos.count; i++) {
        const uz = pos.getY(i);
        if (uz < 0) {
          const taper = 1 - 0.16 * jawSS((-uz - 0.05) / 0.9) + (jawW - 1) * 0.16 * jawSS(-uz / 0.8);
          pos.setX(i, pos.getX(i) * taper);
        }
      }
      pos.needsUpdate = true;
      skull.geometry.computeVertexNormals();
    }
    head.add(skull);
    const nose = mesh(sphere(H * 0.02 * (p.nose_size || 1), 12), skinM, 0, hc - headRz * 0.15, hry * 0.95);
    nose.scale.set(0.8, 1.15, 1.1);
    head.add(nose);
    for (const s of [1, -1]) {
      const ear = mesh(sphere(H * 0.02, 10), skinM, s * hrx * 0.98, hc - headRz * 0.05, 0);
      ear.scale.set(0.55, 1.1, 0.8);
      head.add(ear);
      const eyeW = mesh(sphere(1, 14), std("#f4f1ea", { rough: 0.25 }), s * hrx * 0.42, hc + headRz * 0.1, hry * 0.82);
      eyeW.scale.set(H * 0.0085, H * 0.0068, H * 0.006);
      head.add(eyeW);
      const iris = mesh(sphere(H * 0.0046, 10), std(p.eye_color, { rough: 0.2 }), s * hrx * 0.42, hc + headRz * 0.1, hry * 0.93);
      iris.scale.set(1, 1, 0.55);
      head.add(iris);
      const brow = mesh(new THREE.BoxGeometry(H * 0.03, H * 0.0055, H * 0.007), hairM, s * hrx * 0.44, hc + headRz * 0.34, hry * 0.94);
      brow.rotation.z = s * -0.1; brow.rotation.x = 0.25;
      head.add(brow);
    }
    const mouth = mesh(new THREE.TorusGeometry(H * 0.016, H * 0.0036, 8, 20), std("#9c5546", { rough: 0.55 }), 0, hc - headRz * 0.55, hry * 0.94);
    mouth.scale.set(1.15, 0.55, 1);
    head.add(mouth);

    if (p.glasses && p.glasses !== "none") {
      const frameM = std("#26262b", { rough: 0.35, metal: 0.5 });
      const lensR = H * 0.0165 * (p.head_size || 1);
      const gy = hc + headRz * 0.1, gz = hry * 1.0;
      for (const s of [1, -1]) {
        const gx = s * hrx * 0.42;
        if (p.glasses === "shades") {
          const lens = mesh(sphere(1, 16), std("#101216", { rough: 0.08, metal: 0.25 }), gx, gy, gz);
          lens.scale.set(lensR * 1.3, lensR * 0.66, H * 0.004);
          head.add(lens);
        } else {
          const ring = mesh(new THREE.TorusGeometry(lensR, H * 0.0024, 8, 24), frameM, gx, gy, gz);
          if (p.glasses === "square") ring.scale.set(1.28, 0.84, 1);
          head.add(ring);
        }
        head.add(cylBetween(V(gx + s * lensR * 0.95, gy + lensR * 0.3, gz), V(s * hrx * 0.97, hc + headRz * 0.02, -hry * 0.08), H * 0.0022, H * 0.0022, frameM, 6));
      }
      head.add(cylBetween(V(-lensR * 0.55, gy + lensR * 0.3, gz), V(lensR * 0.55, gy + lensR * 0.3, gz), H * 0.0022, H * 0.0022, frameM, 6));
    }

    // Hair
    const hairStyle = p.hair_style || "short";
    // Tilt the cap backwards (rotation.x < 0 lifts the front edge) so the
    // hairline sits above the brows/eyes instead of covering the face —
    // a uniform thetaLength cap otherwise hides the whole face from the
    // front (beta finding F2/§10.43). With frontLen 1.55 + tilt -0.4 the
    // front edge lands at ~66° from the crown pole (brows ~70°, eyes ~83°),
    // while the back still reaches ~112° (below the ears).
    const cap = (frontLen, scale = 1.08, tilt = -0.4) => {
      const g = new THREE.SphereGeometry(1, seg, Math.max(10, seg * 0.6), 0, Math.PI * 2, 0, frontLen);
      const m = mesh(g, hairM, 0, hc + headRz * 0.10, hry * 0.06);
      m.scale.set(hrx * scale, headRz * scale, hry * scale);
      m.rotation.x = tilt;
      head.add(m);
      return m;
    };
    if (hairStyle === "short") cap(1.55);
    else if (hairStyle === "curly") cap(1.62, 1.2);
    else if (hairStyle === "bald") { /* nothing */ }
    else {
      cap(1.55);
      if (hairStyle === "long") {
        const backLen = H * (0.16 + (p.hair_length ?? 0.5) * 0.38);
        const back = mesh(capsule(H * 0.062, backLen, seg), hairM, 0, hc + headRz * 0.4 - backLen / 2, -hry * 0.78);
        back.scale.z = 0.55;
        head.add(back);
      } else if (hairStyle === "ponytail") {
        const tailLen = H * (0.16 + (p.hair_length ?? 0.5) * 0.34);
        const tail = mesh(capsule(H * 0.026, tailLen, seg), hairM, 0, hc + headRz * 0.6 - tailLen / 2, -hry * 0.95);
        tail.rotation.x = 0.25;
        head.add(tail);
      } else if (hairStyle === "bun") {
        head.add(mesh(sphere(H * 0.038, 14), hairM, 0, hc + headRz * 0.95, -hry * 0.55));
      } else if (hairStyle === "mohawk") {
        const moh = mesh(sphere(1, 14), hairM, 0, hc + headRz * 1.0, 0);
        moh.scale.set(H * 0.013, H * (0.04 + (p.hair_length ?? 0.5) * 0.04), hry * 0.95);
        head.add(moh);
      }
    }
    if (p.beard === "short" || p.beard === "full") {
      const blen = H * (p.beard === "full" ? 0.14 : 0.075);
      const beardM2 = mesh(new THREE.CylinderGeometry(hrx * 0.9, hrx * (p.beard === "full" ? 0.5 : 0.38), blen, seg), hairM, 0, hc - headRz * 0.55 - blen / 2 + headRz * 0.3, hry * 0.2);
      beardM2.scale.z = 0.8;
      beardM2.rotation.x = 0.16;
      head.add(beardM2);
    }
    if (outfit === "armor") {
      const helm = mesh(new THREE.SphereGeometry(1, seg, Math.max(10, seg * 0.6), 0, Math.PI * 2, 0, 1.95), metalM, 0, hc + headRz * 0.08, hry * 0.05);
      helm.scale.set(hrx * 1.14, headRz * 1.14, hry * 1.14);
      helm.rotation.x = -0.65; // face opening: front edge above the eyes
      head.add(helm);
    } else if (outfit === "rogue") {
      const hood = mesh(new THREE.SphereGeometry(1, seg, Math.max(10, seg * 0.6), 0, Math.PI * 2, 0, 1.9), bottomM, 0, hc + headRz * 0.10, -hry * 0.10);
      hood.scale.set(hrx * 1.27, headRz * 1.25, hry * 1.25);
      hood.rotation.x = -0.55; // hood frames the face instead of covering it
      head.add(hood);
    } else if (outfit === "mage") {
      const hatY = hc + headRz * 0.72;
      const brim = mesh(new THREE.CylinderGeometry(hrx * 2.35, hrx * 2.35, H * 0.016, seg), topM, 0, hatY, -hry * 0.04);
      brim.scale.z = hry / Math.max(hrx, 1e-6);
      brim.rotation.x = 0.06;
      head.add(brim);
      const crown = mesh(new THREE.ConeGeometry(hrx * 1.5, H * 0.30, seg), topM, 0, hatY + H * 0.145, -hry * 0.10);
      crown.rotation.x = -0.18;
      crown.scale.z = hry / Math.max(hrx, 1e-6);
      head.add(crown);
      const band = mesh(new THREE.TorusGeometry(hrx * 1.48, H * 0.011, 8, seg * 2), goldM, 0, hatY + H * 0.022, -hry * 0.05);
      band.rotation.x = Math.PI / 2 - 0.06;
      band.scale.set(1, hry / Math.max(hrx, 1e-6), 1);
      head.add(band);
    }
  }

  // Limbs
  const R = {};
  for (const [side, s] of [["R", 1], ["L", -1]]) {
    const clav = new THREE.Group(); clav.position.set(s * H * 0.03, shoulderY - H * 0.66, 0); chest.add(clav);
    const ua = new THREE.Group(); ua.position.set(s * (shoulderX - H * 0.03), 0, 0); clav.add(ua);
    const uaMesh = mesh(capsule(upperR, upperLen, seg), robot ? skinM : skinM, 0, -upperLen / 2, 0);
    ua.add(uaMesh);
    if (robot) ua.add(mesh(sphere(upperR * 1.3, 14), accentM, 0, 0, 0));
    else {
      const sleeveLen = ["formal", "fantasy", "scifi", "armor", "rogue", "mage"].includes(outfit) ? upperLen : upperLen * 0.55;
      const sleeve = mesh(capsule(upperR * 1.3, sleeveLen, seg), outfit === "armor" ? metalM : topM, 0, -sleeveLen / 2, 0);
      ua.add(sleeve);
      if (outfit === "armor") {
        const pau = mesh(sphere(upperR * 1.5, 14), metalM, s * H * 0.01, H * 0.012, 0);
        pau.scale.set(1, 0.8, 1);
        ua.add(pau);
      }
    }
    const el = new THREE.Group(); el.position.y = -upperLen; ua.add(el);
    el.add(mesh(sphere(upperR * 0.78, 12), robot ? darkM : skinM, 0, 0, 0));
    const faMesh = mesh(capsule(foreR, foreLen, seg), skinM, 0, -foreLen / 2, 0);
    el.add(faMesh);
    if (!robot && ["formal", "fantasy", "scifi", "armor", "rogue", "mage"].includes(outfit)) {
      el.add(mesh(capsule(foreR * 1.15, foreLen, seg), outfit === "armor" ? metalM : topM, 0, -foreLen / 2, 0));
    }
    const wr = new THREE.Group(); wr.position.y = -foreLen; el.add(wr);
    const handM = mesh(sphere(1, 12), robot ? darkM : skinM, 0, -handLen * 0.42, 0);
    handM.scale.set(H * 0.027, handLen * 0.48, H * 0.013);
    wr.add(handM);
    if (robot && p.arm_tool === "claws") {
      for (let i = -1; i <= 1; i++) {
        const claw = mesh(new THREE.ConeGeometry(H * 0.009, H * 0.055, 8), skinM, i * H * 0.018, -handLen - H * 0.02, H * 0.006);
        claw.rotation.x = Math.PI + 0.25;
        wr.add(claw);
      }
    }
    if (robot && p.arm_tool === "blaster" && side === "R") {
      const gun = mesh(new RoundedBoxGeometry(H * 0.03, H * 0.09, H * 0.035, 2, H * 0.008), darkM, 0, -handLen * 0.5, H * 0.01);
      gun.rotation.x = 0.5;
      wr.add(gun);
      const barrel = mesh(new THREE.CylinderGeometry(H * 0.011, H * 0.013, H * 0.11, 10), skinM, 0, -handLen * 0.7, H * 0.055);
      barrel.rotation.x = Math.PI / 2 - 0.4;
      wr.add(barrel);
    }

    const th = new THREE.Group(); th.position.set(s * hipX, 0, 0); hips.add(th);
    const legMatTop = robot ? skinM : outfit === "dress" ? skinM : outfit === "armor" ? metalM : bottomM;
    const legMatLow = robot ? skinM : outfit === "dress" || outfit === "sport" ? skinM : outfit === "armor" ? metalM : outfit === "fantasy" ? shoeM : outfit === "rogue" ? leatherM : bottomM;
    if (outfit === "sport") th.add(mesh(capsule(thighR * 1.2, thighLen, seg), bottomM, 0, -thighLen / 2, 0));
    else th.add(mesh(capsule(thighR * 1.18, thighLen, seg), legMatTop, 0, -thighLen / 2, 0));
    const kn = new THREE.Group(); kn.position.y = -thighLen; th.add(kn);
    kn.add(mesh(sphere(thighR * 0.62, 12), robot ? accentM : skinM, 0, 0, 0));
    kn.add(mesh(capsule(thighR * 0.66, shinLen, seg), legMatLow, 0, -shinLen / 2, 0));
    const ft = new THREE.Group(); ft.position.y = -shinLen; kn.add(ft);
    const shoe = mesh(new RoundedBoxGeometry(H * 0.062, H * 0.045, H * 0.145, 2, H * 0.012), shoeM, 0, -H * 0.022, H * 0.045);
    ft.add(shoe);
    R[`upper_arm.${side}`] = ua; R[`forearm.${side}`] = el; R[`hand.${side}`] = wr;
    R[`thigh.${side}`] = th; R[`shin.${side}`] = kn; R[`foot.${side}`] = ft;
    R[`shoulder.${side}`] = clav;
  }
  R.hips = hips; R.spine = spine; R.chest = chest; R.neck = neck; R.head = head;

  const digitigrade = robot && p.leg_style === "digitigrade";
  function pose(t01) {
    const clip = pose.clip || "idle";
    const [, cycles] = CLIP_TIMING[clip] || [4, 1];
    const p6 = 2 * Math.PI * cycles * t01;
    const set = (g, x = 0, y = 0, z = 0) => { if (g) g.rotation.set(x, y, z); };
    hips.position.set(0, hipY, 0);
    root.position.set(0, 0, 0);
    set(R.spine); set(R.chest); set(R.neck); set(R.head);
    for (const side of ["R", "L"]) {
      const s = side === "R" ? 1 : -1;
      set(R[`upper_arm.${side}`], 0, 0, s * 0.16);
      set(R[`forearm.${side}`], -0.12, 0, 0);
      set(R[`hand.${side}`]);
      set(R[`shoulder.${side}`]);
      set(R[`foot.${side}`]);
      if (digitigrade) { set(R[`shin.${side}`], 0.45, 0, 0); set(R[`foot.${side}`], -0.4, 0, 0); }
      else set(R[`shin.${side}`], 0.04, 0, 0);
      set(R[`thigh.${side}`], 0, 0, s * 0.02);
    }
    if (clip === "idle") {
      set(R.chest, 0.035 * Math.sin(p6));
      set(R.head, 0.03 * Math.sin(p6 + 0.6), 0.07 * Math.sin(p6 * 0.5 + 1), 0.03 * Math.sin(p6 * 0.5));
      set(R.upper_arm_L || R[`upper_arm.L`], 0.05 * Math.sin(p6), 0, -0.16);
      set(R[`upper_arm.R`], 0.05 * Math.sin(p6 + 0.4), 0, 0.16);
      hips.position.y = hipY + 0.004 * H * Math.sin(p6);
    } else if (clip === "walk" || clip === "run") {
      const amp = clip === "walk" ? 0.55 : 0.95;
      const kneeAmp = clip === "walk" ? 0.85 : 1.45;
      const lean = clip === "walk" ? 0.06 : 0.2;
      for (const [side, phase] of [["L", 0], ["R", Math.PI]]) {
        const thighX = -amp * Math.sin(p6 + phase);
        const bend = 0.08 + kneeAmp * Math.max(0, Math.sin(p6 + phase - 0.7));
        const shinX = bend + (digitigrade ? 0.45 : 0);
        set(R[`thigh.${side}`], thighX, 0, 0);
        set(R[`shin.${side}`], shinX, 0, 0);
        set(R[`foot.${side}`], -(thighX + shinX) * 0.35, 0, 0);
        set(R[`upper_arm.${side}`], -thighX * (clip === "walk" ? 0.75 : 1), 0, (side === "R" ? 1 : -1) * 0.12);
        set(R[`forearm.${side}`], -(clip === "walk" ? 0.3 : 1.05), 0, 0);
      }
      set(R.chest, lean + 0.03 * Math.sin(2 * p6), 0.08 * Math.sin(p6), 0);
      set(R.head, -lean * 0.6, -0.05 * Math.sin(p6), 0);
      set(R.hips, 0, -0.05 * Math.sin(p6), 0.045 * Math.sin(p6));
      hips.position.y = hipY - (clip === "walk" ? 0.012 : 0.03) * H * Math.abs(Math.cos(p6));
      if (p.root_motion) {
        // Root motion (forward = +Z here). Preview travel is scaled to 30%
        // and centred so the subject stays framed; Blender uses true distance.
        const dist = cycles * (clip === "walk" ? 0.85 : 1.7) * H * 0.3;
        root.position.z = (t01 - 0.5) * dist;
      }
    } else if (clip === "wave") {
      set(R[`upper_arm.R`], -2.55, 0, 0.55);
      set(R[`forearm.R`], -0.3, 0, 0.42 * Math.sin(2 * p6));
      set(R[`hand.R`], 0, 0, 0.35 * Math.sin(2 * p6 + 0.4));
      set(R[`upper_arm.L`], 0.05 * Math.sin(p6), 0, -0.14);
      set(R.head, 0.05, 0, 0.1);
      set(R.chest, 0.04 * Math.sin(p6), 0, 0);
    } else if (clip === "jump") {
      const tau = t01 * 1.5;
      const bump = (c, w) => Math.exp(-(((tau - c) / w) ** 2));
      const crouch = bump(0.22, 0.14) + bump(0.95, 0.14);
      const air = bump(0.58, 0.2);
      hips.position.y = hipY + H * (0.2 * air - 0.075 * crouch);
      hips.position.z = -0.01 * H * crouch;
      for (const side of ["R", "L"]) {
        set(R[`thigh.${side}`], -(0.75 * crouch - 0.1 * air), 0, 0);
        set(R[`shin.${side}`], (1.05 * crouch + 0.55 * air) + (digitigrade ? 0.45 : 0), 0, 0);
        set(R[`upper_arm.${side}`], -(-0.55 * crouch + 2.65 * air), 0, (side === "R" ? 1 : -1) * 0.3);
        set(R[`forearm.${side}`], -(0.25 + 0.15 * crouch), 0, 0);
      }
      set(R.chest, 0.3 * crouch - 0.08 * air, 0, 0);
      set(R.hips, 0.18 * crouch, 0, 0);
    } else if (clip === "dance") {
      const beat = 2 * p6;
      set(R.hips, 0, 0.18 * Math.sin(p6), 0.14 * Math.sin(2 * p6));
      set(R.chest, 0.08 + 0.05 * Math.sin(beat), 0.26 * Math.sin(p6 + 0.5), 0);
      set(R.head, 0.08 * Math.sin(beat + 1), 0, 0.12 * Math.sin(p6));
      for (const [side, s, ph] of [["R", 1, 0], ["L", -1, Math.PI]]) {
        const raise = 0.55 + 0.55 * (0.5 + 0.5 * Math.sin(p6 + ph));
        set(R[`upper_arm.${side}`], -raise * 1.7, 0, s * (0.3 + raise * 0.5));
        set(R[`forearm.${side}`], -(0.45 + 0.35 * Math.sin(beat + ph)), 0, s * 0.2 * Math.sin(beat));
        set(R[`thigh.${side}`], -0.14 * Math.sin(beat + ph), 0, s * 0.08);
        set(R[`shin.${side}`], 0.18 + 0.22 * Math.max(0, Math.sin(beat + ph)), 0, 0);
      }
      hips.position.y = hipY - 0.018 * H + 0.022 * H * Math.abs(Math.sin(Math.PI * 2 * cycles * t01));
    } else if (clip === "jump") {
      // Mirrors the Blender keyframe table: crouch -> launch -> tuck -> land.
      const keys = [
        [0.00, 0.00, -0.08, 0.00, -0.08, 0.00, 0.00],
        [0.22, 0.38, -0.62, 0.34, -0.55, 0.14, -0.05],
        [0.45, 0.72, -0.18, -0.72, 0.28, -0.22, 0.85],
        [0.68, 0.55, -0.85, -0.30, -0.55, -0.05, 0.55],
        [0.85, 0.30, -0.50, 0.25, -0.45, 0.12, -0.04],
        [1.00, 0.00, -0.08, 0.00, -0.08, 0.00, 0.00],
      ];
      let vals = keys[keys.length - 1];
      for (let i = 0; i < keys.length - 1; i++) {
        const a = keys[i], b = keys[i + 1];
        if (t01 >= a[0] && t01 <= b[0]) {
          let u = (t01 - a[0]) / Math.max(b[0] - a[0], 1e-6);
          u = u * u * (3 - 2 * u);
          vals = a.map((v, j) => (j === 0 ? v : v + (b[j] - v) * u));
          break;
        }
      }
      const [, fu, fl, bu, bl, pitch, hgt] = vals;
      for (const side of ["R", "L"]) {
        legs[`front.${side}`].upper.rotation.x = -fu;
        legs[`front.${side}`].lower.rotation.x = -fl;
        legs[`back.${side}`].upper.rotation.x = -bu;
        legs[`back.${side}`].lower.rotation.x = -bl;
      }
      root.rotation.x = pitch * 0.7;
      neckG.rotation.x = -pitch * 0.6;
      const uArc = Math.min(Math.max((t01 - 0.22) / 0.56, 0), 1);
      const arc = uArc > 0 && uArc < 1 ? 4 * uArc * (1 - uArc) : 0;
      root.position.y = S * (0.55 * arc + 0.07 * hgt);
      tailSegs.forEach((g, i) => { g.rotation.x = -(0.25 + 0.3 * hgt) * (1 - i * 0.15); });
    } else if (clip === "sit") {
      const ss = (x) => { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); };
      const s = ss(Math.min(t01 / 0.12, 1)) * (1 - ss(Math.min(Math.max((t01 - 0.9) / 0.1, 0), 1)));
      for (const side of ["R", "L"]) {
        set(R[`thigh.${side}`], -1.32 * s, 0, 0);
        set(R[`shin.${side}`], 1.24 * s, 0, 0);
        set(R[`upper_arm.${side}`], -0.38 * s, 0, (side === "R" ? 1 : -1) * 0.12);
        set(R[`forearm.${side}`], -0.77 * s, 0, 0);
      }
      set(R.chest, 0.1 * s + 0.025 * Math.sin(p6), 0, 0);
      set(R.hips, 0.05 * s, 0, 0);
      hips.position.y = hipY - 0.045 * H * s;
    } else if (clip === "talk") {
      set(R.head, 0.06 * Math.sin(2 * p6) + 0.03, 0.1 * Math.sin(p6 * 0.5), 0.04 * Math.sin(p6));
      set(R.chest, 0.04 * Math.sin(2 * p6), 0, 0);
      set(R[`upper_arm.R`], -0.45 - 0.18 * Math.sin(p6 * 1.5), 0, 0.28);
      set(R[`forearm.R`], -(0.85 + 0.28 * Math.sin(p6 * 3 + 0.8)), 0, 0);
      set(R[`forearm.L`], -0.3, 0, 0);
    }
  }
  pose.clip = "idle";
  const wrappedPose = (t01) => { pose.clip = wrappedPose.clip || "idle"; pose(t01); };
  return { group: root, pose: wrappedPose, centerY: H * 0.52, size: H * 1.25 };
}

// ===========================================================================
// Creature
// ===========================================================================
function buildCreature(p, cfg, seed) {
  const seg = cfg.radial;
  const S = p.size || 1.6;
  const bodyLen = S * 1.35, bodyR = S * (0.30 + (p.bulk ?? 0.5) * 0.10);
  const legTotal = S * (0.45 + (p.leg_length ?? 0.5) * 0.55);
  const bodyZ = legTotal + bodyR * 0.72;
  const bodyY = bodyZ;
  const hr = S * 0.17 * (p.head_size || 1);
  const furM = std(p.fur_color, { rough: 0.9 });
  const bellyM = std(p.belly_color, { rough: 0.9 });
  const darkM = std("#26201d", { rough: 0.45 });
  const hornM = std("#d8cbb2", { rough: 0.5 });

  const root = new THREE.Group();
  const body = mesh(capsule(bodyR, bodyLen * 0.62, seg), furM, 0, bodyY, 0);
  body.rotation.x = Math.PI / 2;
  body.scale.set(1, 1, 1);
  body.scale.y = 1;
  // flatten vertically after rotation: capsule axis now Z, scale local Y (world Y before rotation? use geometry scale)
  body.geometry.scale(1, 1, 1);
  root.add(body);
  const belly = mesh(sphere(bodyR * 0.7, seg), bellyM, 0, bodyY - bodyR * 0.55, 0);
  belly.scale.set(0.85, 0.7, bodyLen * 0.32 / bodyR);
  root.add(belly);

  const neckG = new THREE.Group(); neckG.position.set(0, bodyY + bodyR * 0.3, bodyLen * 0.36); root.add(neckG);
  const neckMesh = mesh(capsule(bodyR * 0.55, S * 0.35, seg), furM, 0, S * 0.08, S * 0.1);
  neckMesh.rotation.x = 0.7;
  neckG.add(neckMesh);
  const headG = new THREE.Group();
  headG.position.set(0, S * (0.12 + (p.neck_length ?? 0.4) * 0.16), S * (0.22 + (p.neck_length ?? 0.4) * 0.2));
  neckG.add(headG);
  const skull = mesh(sphere(hr, seg), furM, 0, 0, hr * 0.3);
  skull.scale.set(0.92, 0.95, 1.12);
  headG.add(skull);
  const snout = mesh(new THREE.CylinderGeometry(hr * 0.34, hr * 0.58, hr * 1.5, seg), furM, 0, -hr * 0.22, hr * 1.55);
  snout.rotation.x = Math.PI / 2 - 0.12;
  headG.add(snout);
  headG.add(mesh(sphere(hr * 0.27, 12), darkM, 0, -hr * 0.3, hr * 2.25));
  for (const s of [1, -1]) {
    headG.add(mesh(sphere(hr * 0.16, 12), std("#191410", { rough: 0.15 }), s * hr * 0.58, hr * 0.22, hr * 0.95));
    if (p.ears === "pointy") {
      const ear = mesh(new THREE.ConeGeometry(hr * 0.3, hr * 1.0, 10), furM, s * hr * 0.55, hr * 1.0, -hr * 0.1);
      ear.rotation.z = s * -0.35; ear.rotation.x = -0.15;
      headG.add(ear);
    } else if (p.ears === "floppy") {
      const ear = mesh(sphere(hr * 0.4, 10), furM, s * hr * 0.95, -hr * 0.15, -hr * 0.1);
      ear.scale.set(0.55, 1.4, 0.9);
      headG.add(ear);
    } else if (p.ears === "round") {
      headG.add(mesh(sphere(hr * 0.3, 10), furM, s * hr * 0.66, hr * 0.72, -hr * 0.15));
    }
    if (p.horns === "small" || p.horns === "large") {
      const L = hr * (p.horns === "small" ? 1.5 : 3.0);
      const horn = mesh(new THREE.ConeGeometry(hr * 0.17, L, 10), hornM, s * hr * 0.5, hr * 0.85, -hr * 0.35);
      horn.rotation.x = 0.75; horn.rotation.z = s * -0.35;
      headG.add(horn);
    } else if (p.horns === "antlers") {
      const main = cylBetween(V(s * hr * 0.42, hr * 0.7, -hr * 0.2), V(s * hr * 1.5, hr * 3.0, -hr * 0.9), hr * 0.12, hr * 0.04, hornM, 8);
      headG.add(main);
      headG.add(cylBetween(V(s * hr * 0.8, hr * 1.5, -hr * 0.45), V(s * hr * 1.3, hr * 2.4, -hr * 0.3), hr * 0.07, hr * 0.02, hornM, 8));
      headG.add(cylBetween(V(s * hr * 1.1, hr * 2.2, -hr * 0.65), V(s * hr * 1.9, hr * 2.9, -hr * 0.5), hr * 0.06, hr * 0.02, hornM, 8));
    }
  }
  if ((p.spikes ?? 0) > 0.05) {
    const n = Math.round(3 + p.spikes * 7);
    for (let i = 0; i < n; i++) {
      const tt = i / Math.max(n - 1, 1);
      const spike = mesh(new THREE.ConeGeometry(S * 0.045, S * (0.1 + p.spikes * 0.14), 8), std("#5d5244", { rough: 0.6 }),
        0, bodyY + bodyR * 0.95, bodyLen * 0.34 - tt * bodyLen * 0.72);
      spike.rotation.x = -0.28;
      root.add(spike);
    }
  }

  // Wings: bat-like membranes mirroring the Blender build (double-sided).
  const wingGroups = [];
  if (p.wings && p.wings !== "none") {
    const wingSpan = p.wings === "large" ? S * 0.95 : S * 0.55;
    const wingMat = std(p.fur_color, { rough: 0.65 });
    wingMat.side = THREE.DoubleSide;
    for (const s of [1, -1]) {
      const base = V(s * bodyR * 0.32, bodyY + bodyR * 0.66, bodyLen * 0.26);
      const tip = base.clone().add(V(s * wingSpan, wingSpan * 0.34, -S * 0.16));
      const back = base.clone().add(V(s * wingSpan * 0.55, -bodyLen * 0.24, 0));
      const trail = tip.clone().add(V(0, -bodyLen * 0.30, S * 0.06));
      const pos = [];
      const nSeg = 7;
      for (let i = 0; i <= nSeg; i++) {
        const tt = i / nSeg;
        const lead = base.clone().lerp(tip, tt);
        const edge = lead.clone().lerp(back, (1 - tt) * 0.85).lerp(trail, tt * 0.55);
        pos.push(edge.x - base.x, edge.y - base.y, edge.z - base.z, lead.x - base.x, lead.y - base.y, lead.z - base.z);
      }
      const idx = [];
      for (let i = 0; i < nSeg; i++) { const a = 2 * i; idx.push(a, a + 2, a + 3, a, a + 3, a + 1); }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      geo.setIndex(idx);
      geo.computeVertexNormals();
      const g = new THREE.Group();
      g.position.copy(base);
      g.add(mesh(geo, wingMat, 0, 0, 0));
      root.add(g);
      wingGroups.push({ g, s });
    }
  }

  if (p.mane && p.mane !== "none") {
    const maneLong = p.mane === "long";
    const maneN = maneLong ? 9 : 6;
    const maneM = std("#5d5244", { rough: 0.85 });
    for (let i = 0; i < maneN; i++) {
      const tt = i / Math.max(maneN - 1, 1);
      const my = bodyY + bodyR * (0.98 - tt * 0.12);
      const mz = bodyLen * 0.34 - tt * bodyLen * (maneLong ? 0.46 : 0.24);
      const rScale = (1.18 - tt * 0.5) * (maneLong ? 1.15 : 0.8);
      const segM = mesh(sphere(S * 0.13 * rScale, 12), maneM, 0, my - S * 0.02, mz);
      segM.scale.set(0.26, 1, 1);
      segM.rotation.x = 0.25;
      root.add(segM);
    }
  }

  const legs = {};
  for (const [name, sx, front] of [["front.R", 1, 1], ["front.L", -1, 1], ["back.R", 1, -1], ["back.L", -1, -1]]) {
    const upper = new THREE.Group();
    upper.position.set(sx * bodyR * 0.62, bodyY - bodyR * 0.35, front * bodyLen * 0.30);
    root.add(upper);
    const upLen = legTotal * 0.5;
    upper.add(mesh(capsule(bodyR * 0.34, upLen, seg), furM, 0, -upLen / 2, 0));
    const lower = new THREE.Group(); lower.position.y = -upLen; upper.add(lower);
    const lowLen = legTotal * 0.5;
    lower.add(mesh(capsule(S * 0.07, lowLen, seg), furM, 0, -lowLen / 2, 0));
    const paw = mesh(sphere(S * 0.09, 12), furM, 0, -lowLen, S * 0.05);
    paw.scale.set(1, 0.55, 1.5);
    lower.add(paw);
    legs[name] = { upper, lower };
  }

  const tailSegs = [];
  let parent = root;
  let p0 = V(0, bodyY + bodyR * 0.3, -bodyLen * 0.42);
  for (let i = 0; i < 3; i++) {
    const g = new THREE.Group();
    g.position.copy(i === 0 ? p0 : V(0, 0, -(S * 0.22)));
    parent.add(g);
    const tailStyle = p.tail_style || "long";
    const tailLenF = tailStyle === "none" ? 0.06 : tailStyle === "short" ? 0.45 : 1;
    const segLen = S * (0.18 + (p.tail_length ?? 0.6) * 0.16) * tailLenF;
    const clubF = tailStyle === "club" ? [1, 1.1, 2.1][i] : 1;
    const m = mesh(capsule(S * (0.07 - i * 0.016) * clubF, segLen, Math.max(seg - 6, 10)), i === 2 ? bellyM : furM, 0, segLen * 0.3, -segLen / 2);
    if (tailStyle === "spade" && i === 2) m.scale.set(1.8, 1, 0.45);
    m.rotation.x = Math.PI / 2 - 0.55;
    g.add(m);
    tailSegs.push(g);
    parent = g;
  }
  const bodyRoot = new THREE.Group(); // not used; root used directly
  root.add(bodyRoot);

  const wrappedPose = (t01) => {
    const clip = wrappedPose.clip || "idle";
    const [, cycles] = CLIP_TIMING[clip] || [4, 1];
    const p6 = 2 * Math.PI * cycles * t01;
    root.position.set(0, 0, 0);
    root.rotation.set(0, 0, 0);
    neckG.rotation.set(0, 0, 0); headG.rotation.set(0, 0, 0);
    for (const k of Object.keys(legs)) { legs[k].upper.rotation.set(0, 0, 0); legs[k].lower.rotation.set(0.08, 0, 0); }
    tailSegs.forEach((g, i) => g.rotation.set(0.1 * Math.sin(p6 - i * 0.7), 0.16 * Math.sin(p6 - i * 0.7), 0));
    for (const w of wingGroups) w.g.rotation.set(0, 0, 0);
    if (wingGroups.length) {
      const [flapAmp, flapFreq] = clip === "idle" ? [0.16, 1.0] : clip === "walk" ? [0.10, 2.0] : clip === "run" || clip === "jump" ? [0.30, 2.0] : [0.05, 1.0];
      const flap = flapAmp * Math.sin(2 * Math.PI * flapFreq * t01 * cycles + 0.6);
      const fold = clip === "sit" ? -0.55 : 0;
      for (const w of wingGroups) w.g.rotation.z = w.s * flap + fold * w.s;
    }
    body.scale.set(1, 1 + 0.02 * Math.sin(p6), 1);
    if (clip === "idle") {
      neckG.rotation.x = 0.05 * Math.sin(p6 + 0.7);
      headG.rotation.set(0.04 * Math.sin(p6 + 1.2), 0.1 * Math.sin(p6 * 0.5 + 0.8), 0);
      tailSegs.forEach((g, i) => { g.rotation.y = 0.2 * Math.sin(p6 - i * 0.7); });
    } else if (clip === "walk" || clip === "run") {
      const amp = clip === "walk" ? 0.42 : 0.62;
      const phases = clip === "walk"
        ? { "front.R": 0, "back.L": 0, "front.L": Math.PI, "back.R": Math.PI }
        : { "front.R": 0.25, "front.L": -0.25, "back.R": Math.PI + 0.25, "back.L": Math.PI - 0.25 };
      for (const [name, phase] of Object.entries(phases)) {
        legs[name].upper.rotation.x = -amp * Math.sin(p6 + phase);
        legs[name].lower.rotation.x = 0.1 + (clip === "walk" ? 0.55 : 0.95) * Math.max(0, Math.sin(p6 + phase - 0.8));
      }
      neckG.rotation.x = -(clip === "run" ? 0.1 : 0.04) * Math.sin(p6 + 0.5);
      headG.rotation.x = 0.04 * Math.sin(p6 + 1.1);
      root.position.y = -(clip === "walk" ? 0.018 : 0.035) * S * Math.abs(Math.sin(p6));
      root.rotation.x = (clip === "run" ? 0.07 : 0.03) * Math.sin(p6);
      if (p.root_motion) {
        // Forward is -X for the creature; preview-scaled like the humanoid.
        const dist = cycles * (clip === "walk" ? 0.8 : 1.5) * S * 0.3;
        root.position.x = -(t01 - 0.5) * dist;
      }
    } else if (clip === "sit") {
      const ss = (x) => { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); };
      const s = ss(Math.min(t01 / 0.15, 1)) * (1 - ss(Math.min(Math.max((t01 - 0.88) / 0.12, 0), 1)));
      legs["back.R"].upper.rotation.x = -0.9 * s; legs["back.L"].upper.rotation.x = -0.9 * s;
      legs["back.R"].lower.rotation.x = 0.08 + 1.0 * s; legs["back.L"].lower.rotation.x = 0.08 + 1.0 * s;
      root.position.y = -bodyR * 0.4 * s;
      root.rotation.x = 0.28 * s;
      neckG.rotation.x = -0.3 * s + 0.03 * Math.sin(p6);
      headG.rotation.y = 0.08 * Math.sin(p6 * 0.5 + 0.5);
    }
  };
  return { group: root, pose: wrappedPose, centerY: bodyY * 0.75, size: Math.max(bodyLen, bodyY + bodyR) * 1.5 };
}

// ===========================================================================
// Car
// ===========================================================================
function buildCar(p, cfg) {
  const seg = cfg.radial;
  const style = p.style || "sedan";
  const length = p.length || 4.3, width = p.width || 1.85;
  const factors = {
    sedan: [1.0, 0.46, 0.36, 0.33], suv: [1.35, 0.52, 0.42, 0.36],
    sports: [0.82, 0.38, 0.30, 0.34], pickup: [1.18, 0.36, 0.40, 0.38],
  }[style];
  const bodyH = (p.body_height || 0.62) * factors[0];
  const cabinLen = length * factors[1], cabinH = factors[2];
  const wheelR = factors[3] * (p.wheel_size || 1) * (length / 4.3);
  const paintM = std(p.color, { rough: 0.32, metal: 0.65 });
  const glassM = std(p.glass_tint, { rough: 0.08, metal: 0.2 });
  const darkM = std("#1d2126", { rough: 0.6, metal: 0.3 });
  const rimM = std(p.rim_color, { rough: 0.28, metal: 0.95 });
  const tireM = std("#17181a", { rough: 0.92 });

  const root = new THREE.Group();
  const bodyG = new THREE.Group(); root.add(bodyG);
  const bodyBottom = wheelR * 0.92;
  const body = mesh(new RoundedBoxGeometry(width, bodyH, length * 0.98, 4, Math.min(bodyH * 0.3, 0.09)), paintM, 0, bodyBottom + bodyH / 2, 0);
  bodyG.add(body);
  const cabinCenterZ = -(p.cabin_pos || 0) * length * 0.28 - (style === "pickup" ? -length * 0.16 : 0);
  const cabinZ = style === "pickup" ? -length * 0.16 + cabinCenterZ : cabinCenterZ;
  const cabin = mesh(new RoundedBoxGeometry(width * 0.86, cabinH, cabinLen, 4, 0.07), glassM, 0, bodyBottom + bodyH * 0.84 + cabinH / 2, cabinZ);
  bodyG.add(cabin);
  const roof = mesh(new RoundedBoxGeometry(width * 0.8, bodyH * 0.09, cabinLen * 0.52, 3, 0.03), paintM, 0, bodyBottom + bodyH * 0.84 + cabinH * 0.98, cabinZ);
  bodyG.add(roof);
  if (p.roof_box) {
    const rboxH = bodyH * 0.24;
    const rboxY = bodyBottom + bodyH * 0.84 + cabinH * 0.98 + bodyH * 0.045 + rboxH / 2 - 0.015;
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.52, rboxH, cabinLen * 0.5, 3, bodyH * 0.05), darkM, 0, rboxY, cabinZ));
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.54, rboxH * 0.3, cabinLen * 0.49, 2, bodyH * 0.04), paintM, 0, rboxY + rboxH * 0.38, cabinZ));
  }
  // Lights/grille/bumpers (front = +Z)
  const hlM = std("#fff2cf", { emission: "#ffe9b0", emissionStrength: 1.6, rough: 0.2 });
  const tlM = std("#c01824", { emission: "#e01a28", emissionStrength: 1.4, rough: 0.2 });
  for (const s of [1, -1]) {
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.2, bodyH * 0.16, 0.05, 2, 0.012), hlM, s * width * 0.33, bodyBottom + bodyH * 0.55, length * 0.49));
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.22, bodyH * 0.15, 0.05, 2, 0.012), tlM, s * width * 0.34, bodyBottom + bodyH * 0.58, -length * 0.49));
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.94, bodyH * 0.24, 0.14, 2, 0.03), darkM, 0, bodyBottom + bodyH * 0.16, length * 0.48));
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.94, bodyH * 0.24, 0.14, 2, 0.03), darkM, 0, bodyBottom + bodyH * 0.16, -length * 0.48));
    const mirror = mesh(new RoundedBoxGeometry(0.05, 0.09, 0.11, 2, 0.015), paintM, s * width * 0.52, bodyBottom + bodyH * 0.84 + cabinH * 0.62, cabinZ + cabinLen * 0.42);
    bodyG.add(mirror);
  }
  bodyG.add(mesh(new RoundedBoxGeometry(width * 0.52, bodyH * 0.3, 0.05, 2, 0.015), darkM, 0, bodyBottom + bodyH * 0.42, length * 0.495));
  if (style === "pickup") {
    const bedFrontZ = cabinZ - cabinLen * 0.5;
    const bedRearZ = -length * 0.47;
    const bedLen = Math.abs(bedFrontZ - bedRearZ);
    for (const s of [1, -1]) {
      bodyG.add(mesh(new RoundedBoxGeometry(0.07, bodyH * 0.52, bedLen, 2, 0.02), paintM, s * (width * 0.44), bodyBottom + bodyH * 0.95, (bedFrontZ + bedRearZ) / 2));
    }
    bodyG.add(mesh(new RoundedBoxGeometry(width * 0.9, bodyH * 0.52, 0.07, 2, 0.02), paintM, 0, bodyBottom + bodyH * 0.95, bedRearZ));
  }
  let spoilerAmt = p.spoiler || 0;
  if (style === "sports") spoilerAmt = Math.max(spoilerAmt, 0.85);
  if (spoilerAmt > 0.3) {
    const sz = bodyBottom + bodyH + bodyH * (0.1 + spoilerAmt * 0.35);
    const wing = mesh(new RoundedBoxGeometry(width * 0.92, 0.035, 0.22, 2, 0.01), darkM, 0, sz, -length * 0.44);
    wing.rotation.x = -0.14;
    bodyG.add(wing);
    for (const s of [1, -1]) bodyG.add(mesh(new THREE.BoxGeometry(0.045, sz - bodyBottom - bodyH + 0.03, 0.1), darkM, s * width * 0.28, (sz + bodyBottom + bodyH) / 2, -length * 0.44));
  }

  if (p.bullbar) {
    const chromeM = std("#d5d9de", { rough: 0.2, metal: 0.9 });
    const barZ = length * 0.5 + 0.1;
    const barR = 0.028;
    for (const bx of [-width * 0.32, 0, width * 0.32]) {
      bodyG.add(cylBetween(V(bx, bodyBottom + bodyH * 0.05, barZ), V(bx, bodyBottom + bodyH * 0.68, barZ), barR, barR, chromeM, 10));
    }
    for (const fz of [0.3, 0.6]) {
      bodyG.add(cylBetween(V(-width * 0.32, bodyBottom + bodyH * fz, barZ), V(width * 0.32, bodyBottom + bodyH * fz, barZ), barR, barR, chromeM, 10));
    }
    for (const s of [1, -1]) {
      bodyG.add(cylBetween(V(s * width * 0.32, bodyBottom + bodyH * 0.12, barZ), V(s * width * 0.32, bodyBottom + bodyH * 0.12, length * 0.47), barR * 0.9, barR * 0.9, chromeM, 8));
    }
  }

  const wheels = [];
  const wheelX = width * 0.5 - wheelR * 0.28;
  for (const [wx, wz] of [[wheelX, length * 0.28], [-wheelX, length * 0.28], [wheelX, -length * 0.28], [-wheelX, -length * 0.28]]) {
    const wg = new THREE.Group(); wg.position.set(wx, wheelR, wz); root.add(wg);
    const tire = mesh(new THREE.TorusGeometry(wheelR * 0.72, wheelR * 0.3, 12, Math.max(seg, 20)), tireM);
    tire.rotation.y = Math.PI / 2;
    wg.add(tire);
    const rim = mesh(new THREE.CylinderGeometry(wheelR * 0.46, wheelR * 0.46, wheelR * 0.22, Math.max(Math.floor(seg / 2) + 6, 14)), rimM);
    rim.rotation.z = Math.PI / 2;
    wg.add(rim);
    wheels.push(wg);
  }

  const wrappedPose = (t01) => {
    const clip = wrappedPose.clip || "idle";
    const [, cycles] = CLIP_TIMING[clip] || [3, 1];
    bodyG.position.y = 0; bodyG.rotation.set(0, 0, 0);
    root.rotation.set(0, 0, 0);
    wheels.forEach((w) => w.rotation.set(0, 0, 0));
    if (clip === "drive") {
      wheels.forEach((w) => w.rotation.x = 2 * Math.PI * cycles * t01);
      bodyG.position.y = 0.006 * Math.sin(2 * Math.PI * cycles * 2 * t01);
      bodyG.rotation.x = 0.004 * Math.sin(2 * Math.PI * cycles * t01);
    } else if (clip === "turntable") {
      root.rotation.y = 2 * Math.PI * t01;
    } else {
      bodyG.position.y = 0.0025 * Math.sin(2 * Math.PI * t01);
    }
  };
  return { group: root, pose: wrappedPose, centerY: bodyBottom + bodyH * 0.6, size: length * 0.95 };
}

// ===========================================================================
// Sword / tree / rock
// ===========================================================================
function buildSword(p, cfg) {
  let bladeLen = p.blade_length || 1.0, bladeW = p.blade_width || 0.07;
  let curveAmt = p.curve || 0;
  if (p.blade_style === "curved") curveAmt = Math.max(curveAmt, 0.55);
  else if (p.blade_style === "dagger") { bladeLen *= 0.45; bladeW *= 1.45; curveAmt = 0; }
  else curveAmt = 0;
  const gripLen = bladeLen * 0.28;
  const bladeM = std(p.blade_color, { rough: 0.24, metal: 0.95 });
  const gripM = std(p.grip_color, { rough: 0.85 });
  const guardM = std("#b08d3e", { rough: 0.3, metal: 0.95 });
  const gemM = std(p.gem_color, { rough: 0.12, emission: p.gem_color, emissionStrength: 0.55 });
  const root = new THREE.Group();
  const grip = mesh(new THREE.CylinderGeometry(bladeW * 0.27, bladeW * 0.3, gripLen, Math.max(Math.floor(cfg.radial / 2), 10)), gripM, 0, gripLen / 2, 0);
  root.add(grip);
  if (cfg.detail >= 0.4) {
    const wraps = Math.max(Math.round(gripLen / (bladeW * 0.55)), 3);
    for (let i = 0; i < wraps; i++) {
      const w = mesh(new THREE.TorusGeometry(bladeW * 0.3, bladeW * 0.045, 6, 16), guardM, 0, gripLen * (i + 0.5) / wraps, 0);
      w.rotation.x = Math.PI / 2;
      root.add(w);
    }
  }
  root.add(mesh(sphere(bladeW * 0.42, 14), guardM, 0, -bladeW * 0.25, 0));
  const guardY = gripLen;
  if (p.guard_style === "round") {
    const g = mesh(new THREE.TorusGeometry(bladeW * 1.4, bladeW * 0.2, 10, 24), guardM, 0, guardY, 0);
    g.rotation.x = Math.PI / 2;
    root.add(g);
  } else {
    root.add(mesh(new RoundedBoxGeometry(bladeW * (p.guard_style === "gem" ? 4.2 : 4.8), bladeW * 0.55, bladeW * 0.5, 2, bladeW * 0.08), guardM, 0, guardY, 0));
    for (const s of [1, -1]) root.add(mesh(sphere(bladeW * 0.2, 10), guardM, s * bladeW * 2.3, guardY, 0));
    if (p.guard_style === "gem") root.add(mesh(sphere(bladeW * 0.4, 12), gemM, 0, guardY, -bladeW * 0.4));
  }
  const bladeG = new THREE.Group(); bladeG.position.y = guardY; root.add(bladeG);
  const blade = mesh(new THREE.CylinderGeometry(0.002, bladeW * 0.5, bladeLen, 4), bladeM, 0, bladeLen / 2, 0);
  blade.rotation.y = Math.PI / 4;
  blade.scale.z = 0.38;
  bladeG.add(blade);
  bladeG.rotation.z = -curveAmt * 0.16;
  const total = gripLen + bladeLen;
  const wrappedPose = (t01) => {
    const clip = wrappedPose.clip || "idle";
    root.position.set(0, 0, 0); root.rotation.set(0, 0, 0);
    if (clip === "spin") { root.rotation.y = 2 * Math.PI * t01; root.position.y = 0.02 * Math.sin(4 * Math.PI * t01); }
    else if (clip === "float") {
      root.position.y = total * 0.12 + 0.09 * Math.sin(2 * Math.PI * t01);
      root.rotation.set(0.12 * Math.sin(2 * Math.PI * t01 + 1), 0.4 * Math.sin(Math.PI * t01), 0);
    } else {
      root.position.y = 0.015 * Math.sin(2 * Math.PI * t01);
      root.rotation.set(0.03 * Math.sin(2 * Math.PI * t01), 0, 0.05 * Math.sin(2 * Math.PI * t01 + 0.7));
    }
  };
  return { group: root, pose: wrappedPose, centerY: total * 0.45, size: total * 1.0 };
}

function buildShield(p, cfg) {
  const R = p.size || 0.62;
  const curv = p.curvature ?? 0.5;
  const shape = p.shape || "heater";
  const outline = (() => {
    const n = 36;
    if (shape === "round") return Array.from({ length: n }, (_, i) => [Math.cos(2 * Math.PI * i / n), Math.sin(2 * Math.PI * i / n)]);
    const half = {
      heater: [[0, 0.78], [0.45, 0.78], [0.82, 0.72], [0.97, 0.45], [1.0, 0.1], [0.94, -0.25], [0.78, -0.6], [0.52, -0.9], [0.24, -1.08], [0, -1.16]],
      kite: [[0, 0.85], [0.4, 0.82], [0.68, 0.62], [0.8, 0.3], [0.78, -0.05], [0.62, -0.5], [0.38, -0.92], [0.16, -1.2], [0, -1.32]],
      tower: [[0, 0.92], [0.5, 0.95], [0.74, 0.88], [0.8, 0.6], [0.8, -0.55], [0.66, -0.85], [0.3, -1.0], [0, -1.04]],
    }[shape];
    const poly = [...half, ...half.slice(1, -1).reverse().map(([x, z]) => [-x, z])];
    const pts = [];
    for (let i = 0; i < n; i++) {
      const a = 2 * Math.PI * i / n, dx = Math.cos(a), dz = Math.sin(a);
      let best = null;
      for (let j = 0; j < poly.length; j++) {
        const [x1, z1] = poly[j], [x2, z2] = poly[(j + 1) % poly.length];
        const ex = x2 - x1, ez = z2 - z1;
        const det = dx * -ez - dz * -ex;
        if (Math.abs(det) < 1e-9) continue;
        const tt = (x1 * -ez - z1 * -ex) / det;
        const uu = (dx * z1 - dz * x1) / det;
        if (tt > 0 && uu >= 0 && uu <= 1 && (best === null || tt < best)) best = tt;
      }
      const r = best ?? 1;
      pts.push([dx * r, dz * r]);
    }
    return pts;
  })();
  const cz = -Math.min(...outline.map(([, z]) => z)) * R + 0.02;
  const bulge = (tt) => curv * 0.16 * R * (1 - tt * tt); // toward viewer (+Z)
  const faceM = std(p.face_color, { rough: 0.38, metal: 0.85 });
  const rimM = std(p.rim_color, { rough: 0.3, metal: 0.92 });
  const emblemM = std(p.emblem_color, { rough: 0.45, metal: 0.55 });
  const leatherM2 = std("#4a3220", { rough: 0.85 });
  const root = new THREE.Group();
  const n = outline.length;
  const buildGrid = (depthFn, flip) => {
    const pos = [], idx = [];
    pos.push(0, cz, depthFn(0));
    const rings = [];
    for (const tt of [0.25, 0.5, 0.75, 0.9, 1.0]) {
      const ring = [];
      for (const [x, z] of outline) { ring.push(pos.length / 3); pos.push(x * tt * R, cz + z * tt * R, depthFn(tt)); }
      rings.push(ring);
    }
    for (let i = 0; i < n; i++) {
      if (flip) idx.push(0, rings[0][(i + 1) % n], rings[0][i]);
      else idx.push(0, rings[0][i], rings[0][(i + 1) % n]);
    }
    for (let j = 0; j < rings.length - 1; j++) {
      for (let i = 0; i < n; i++) {
        const a = rings[j][i], b = rings[j][(i + 1) % n], c = rings[j + 1][(i + 1) % n], d = rings[j + 1][i];
        if (flip) idx.push(a, b, c, a, c, d); else idx.push(a, d, c, a, c, b);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setIndex(idx);
    g.computeVertexNormals();
    return g;
  };
  const thick = 0.035 * R;
  const face = mesh(buildGrid(bulge, false), faceM, 0, 0, 0);
  faceM.side = THREE.DoubleSide;
  root.add(face);
  const back = mesh(buildGrid(() => -thick, true), leatherM2, 0, 0, 0);
  leatherM2.side = THREE.DoubleSide;
  root.add(back);
  // Rim band
  {
    const pos = [], idx = [];
    const rings = [];
    for (const tt of [0.9, 1.0]) {
      const ring = [];
      for (const [x, z] of outline) { ring.push(pos.length / 3); pos.push(x * tt * R, cz + z * tt * R, bulge(tt) + 0.007); }
      rings.push(ring);
    }
    for (let i = 0; i < n; i++) idx.push(rings[0][i], rings[1][i], rings[1][(i + 1) % n], rings[0][i], rings[1][(i + 1) % n], rings[0][(i + 1) % n]);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setIndex(idx);
    g.computeVertexNormals();
    rimM.side = THREE.DoubleSide;
    root.add(mesh(g, rimM, 0, 0, 0));
  }
  const z0 = bulge(0);
  if (p.emblem === "cross") {
    root.add(mesh(new THREE.BoxGeometry(0.17 * R, 0.92 * R, 0.016), emblemM, 0, cz, z0 + 0.004));
    root.add(mesh(new THREE.BoxGeometry(0.66 * R, 0.17 * R, 0.016), emblemM, 0, cz + 0.12 * R, z0 + 0.004));
  } else if (p.emblem === "stripe") {
    root.add(mesh(new THREE.BoxGeometry(1.55 * R, 0.24 * R, 0.016), emblemM, 0, cz, z0 + 0.004));
  } else if (p.emblem === "disc") {
    const d = mesh(new THREE.CylinderGeometry(0.3 * R, 0.3 * R, 0.014, 24), emblemM, 0, cz, z0 + 0.004);
    d.rotation.x = Math.PI / 2;
    root.add(d);
  }
  if (p.boss === "dome") {
    const b = mesh(sphere(1, 18), rimM, 0, cz, z0 + 0.01);
    b.scale.set(0.23 * R, 0.23 * R, 0.10 * R);
    root.add(b);
  } else if (p.boss === "spike") {
    const s = mesh(new THREE.ConeGeometry(0.085 * R, 0.34 * R, 14), rimM, 0, cz, z0 + 0.17 * R);
    s.rotation.x = Math.PI / 2;
    root.add(s);
  }
  root.add(mesh(new THREE.BoxGeometry(0.55 * R, 0.09 * R, 0.045), leatherM2, 0, cz, -thick - 0.02));
  const totalH = cz + Math.max(...outline.map(([, z]) => z)) * R - 0.02;
  const wrappedPose = (t01) => {
    const clip = wrappedPose.clip || "idle";
    root.position.set(0, 0, 0); root.rotation.set(0, 0, 0);
    if (clip === "spin") { root.rotation.y = 2 * Math.PI * t01; root.position.y = 0.02 * Math.sin(4 * Math.PI * t01); }
    else if (clip === "float") {
      root.position.y = totalH * 0.12 + 0.09 * Math.sin(2 * Math.PI * t01);
      root.rotation.set(0.12 * Math.sin(2 * Math.PI * t01 + 1), 0.4 * Math.sin(Math.PI * t01), 0);
    } else {
      root.position.y = 0.015 * Math.sin(2 * Math.PI * t01);
      root.rotation.set(0.03 * Math.sin(2 * Math.PI * t01), 0, 0.05 * Math.sin(2 * Math.PI * t01 + 0.7));
    }
  };
  return { group: root, pose: wrappedPose, centerY: totalH * 0.5, size: totalH * 1.05 };
}

function buildTree(p, cfg, seed) {
  const rng = mulberry32(seed);
  const H = p.height || 3.5;
  const style = p.style || "leafy";
  const barkM = std("#6b4a2f", { rough: 0.9 });
  let leafM = std(p.leaf_color, { rough: 0.75 });
  let leaf2M = std(p.leaf_color_2, { rough: 0.75 });
  if (style === "cherry") { leafM = std("#e8a7bf", { rough: 0.7 }); leaf2M = std("#f4c9d8", { rough: 0.7 }); }
  if (style === "autumn") { leafM = std("#d06a26", { rough: 0.75 }); leaf2M = std("#e09a35", { rough: 0.75 }); }
  if (style === "pine") { leafM = leaf2M = std("#2d4d2a", { rough: 0.85 }); }
  const root = new THREE.Group();
  const trunkR = 0.045 * H * (p.trunk_thickness || 1);
  const jitterGeo = (geo, amt) => {
    const pos = geo.attributes.position;
    const v = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i);
      const n = 1 + amt * (Math.sin(v.x * 12.3 + seed) * Math.sin(v.y * 9.1) + Math.sin(v.z * 11.7));
      pos.setXYZ(i, v.x * n, v.y * n, v.z * n);
    }
    geo.computeVertexNormals();
    return geo;
  };
  if (style === "pine") {
    root.add(cylBetween(V(0, 0, 0), V(0, H * 0.55, 0), trunkR, trunkR * 0.45, barkM, Math.max(Math.floor(cfg.radial / 2), 8)));
    for (let i = 0; i < 4; i++) {
      const tt = i / 3;
      const cone = mesh(new THREE.ConeGeometry(H * 0.30 * (1 - tt * 0.72), H * 0.30, Math.max(cfg.radial, 14)), i % 2 ? leaf2M : leafM, 0, H * (0.42 + tt * 0.52) + H * 0.15, 0);
      root.add(cone);
    }
  } else {
    const tips = [];
    const branch = (start, dir, len, radius, depth) => {
      const end = start.clone().addScaledVector(dir, len);
      root.add(cylBetween(start, end, radius, radius * 0.62, barkM, Math.max(cfg.radial - 4, 8)));
      if (depth <= 0) { tips.push(end); return; }
      const nChild = depth > 1 ? 2 : 1 + Math.floor(rng() * 2);
      for (let i = 0; i < nChild; i++) {
        const yaw = rng() * Math.PI * 2;
        const spread = 0.35 + rng() * 0.5;
        const nd = V(Math.cos(yaw) * spread, 0.55 + rng() * 0.45, Math.sin(yaw) * spread).normalize();
        const blended = dir.clone().multiplyScalar(0.55).add(nd).normalize();
        branch(end, blended, len * (0.62 + rng() * 0.18), radius * 0.62, depth - 1);
      }
      tips.push(end);
    };
    const mid = V(0, H * 0.42, 0);
    root.add(cylBetween(V(0, -H * 0.02, 0), mid, trunkR, trunkR * 0.7, barkM, cfg.radial));
    const nBr = Math.max(p.branches || 5, 2);
    for (let i = 0; i < nBr; i++) {
      const yaw = (2 * Math.PI * i) / nBr + (rng() - 0.5) * 0.6;
      const spread = 0.45 + rng() * 0.45;
      const dir = V(Math.cos(yaw) * spread, 0.7 + rng() * 0.45, Math.sin(yaw) * spread).normalize();
      branch(mid.clone().lerp(V(0, 0, 0), rng() * 0.25), dir, H * (0.3 + rng() * 0.12), trunkR * 0.55, 2);
    }
    const clusterR = H * 0.105 * (0.5 + (p.foliage_density ?? 0.6));
    tips.forEach((tip, i) => {
      if (i % 3 === 0 && rng() < 0.25) return;
      const r = clusterR * (0.75 + rng() * 0.5);
      const blob = mesh(jitterGeo(new THREE.IcosahedronGeometry(r, 1), 0.08), i % 2 ? leaf2M : leafM,
        tip.x + (rng() - 0.5) * H * 0.08, tip.y + r * 0.25, tip.z + (rng() - 0.5) * H * 0.08);
      root.add(blob);
    });
    root.add(mesh(jitterGeo(new THREE.IcosahedronGeometry(clusterR * 0.95, 1), 0.07), leafM, 0, H * 0.95, 0));
  }
  const wrappedPose = (t01) => {
    const clip = wrappedPose.clip || "idle";
    root.rotation.set(0, 0, 0);
    if (clip === "sway") root.rotation.set(0.035 * Math.sin(2 * Math.PI * t01), 0, 0.025 * Math.sin(2 * Math.PI * t01 + 1.3));
    else if (clip === "spin") root.rotation.y = 2 * Math.PI * t01;
    else root.rotation.z = 0.008 * Math.sin(2 * Math.PI * t01);
  };
  return { group: root, pose: wrappedPose, centerY: H * 0.45, size: H * 0.8 };
}

function buildRock(p, cfg, seed) {
  const size = p.size || 1.2, jagged = p.jagged ?? 0.5;
  const rockM = std(p.color, { rough: 0.92, flat: true });
  const crystalM = std(p.crystal_color, { rough: 0.16, emission: p.crystal_color, emissionStrength: 0.35, opacity: 0.95 });
  const root = new THREE.Group();
  const rockBlob = (r, detail) => {
    const geo = new THREE.IcosahedronGeometry(r, detail);
    const pos = geo.attributes.position;
    const v = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i);
      const d = v.clone().normalize();
      const broad = Math.sin(d.x * 5.1 + seed) * 0.45 + Math.sin(d.y * 6.3 + seed * 1.7 + d.z * 3) * 0.3 + Math.sin(d.z * 7.7 + d.x * 2) * 0.25;
      const fine = Math.sin(d.x * 12 + seed) * Math.sin(d.y * 11) * Math.sin(d.z * 13);
      const f = 1 + jagged * (0.4 * broad + 0.2 * fine);
      pos.setXYZ(i, v.x * f, v.y * f * 0.78, v.z * f);
    }
    geo.computeVertexNormals();
    return geo;
  };
  const detail = cfg.radial <= 12 ? 1 : cfg.radial <= 20 ? 2 : 3;
  const crystal = (len, rad) => {
    const g = new THREE.Group();
    const prism = mesh(new THREE.CylinderGeometry(rad * 0.72, rad, len * 0.72, 6), crystalM, 0, len * 0.36, 0);
    const tip = mesh(new THREE.ConeGeometry(rad * 0.72, len * 0.3, 6), crystalM, 0, len * 0.72 + len * 0.15, 0);
    g.add(prism, tip);
    return g;
  };
  if (p.type === "rock") {
    root.add(mesh(rockBlob(size * 0.72, detail), rockM, 0, size * 0.42, 0));
    if (cfg.detail >= 0.4) {
      const rng = mulberry32(seed);
      for (let i = 0; i < 3; i++) {
        root.add(mesh(rockBlob(size * (0.22 + rng() * 0.16), 1), rockM, (rng() - 0.5) * size * 1.1, size * 0.16, (rng() - 0.5) * size));
      }
    }
  } else if (p.type === "crystal") {
    const c = crystal(size * 1.5, size * 0.3);
    c.rotation.z = 0.12;
    root.add(c);
  } else {
    root.add(mesh(rockBlob(size * 0.62, detail), rockM, 0, size * 0.18, 0));
    const specs = [[0, 0, 0.05, 1.15, 0.3], [-0.38, 0.1, -0.45, 0.8, 0.22], [0.4, -0.08, 0.5, 0.7, 0.2], [0.08, 0.42, 0.1, 0.55, 0.16], [-0.15, -0.38, -0.2, 0.5, 0.15]];
    const count = 3 + Math.round(cfg.detail * 2);
    specs.slice(0, count).forEach(([ox, oy, tilt, lf, rf], i) => {
      const c = crystal(size * lf, size * rf);
      c.position.set(ox * size, size * 0.3, oy * size);
      c.rotation.z = tilt;
      c.rotation.x = i * 0.4;
      root.add(c);
    });
  }
  const lift = size * 0.35;
  const wrappedPose = (t01) => {
    const clip = wrappedPose.clip || "idle";
    root.position.set(0, 0, 0); root.rotation.set(0, 0, 0);
    if (clip === "spin") { root.rotation.y = 2 * Math.PI * t01; root.position.y = lift; }
    else if (clip === "float") {
      root.position.y = lift + size * 0.1 * Math.sin(2 * Math.PI * t01);
      root.rotation.set(0.1 * Math.sin(2 * Math.PI * t01 + 0.8), 0.3 * Math.sin(Math.PI * t01), 0.06 * Math.sin(2 * Math.PI * t01));
    }
  };
  return { group: root, pose: wrappedPose, centerY: size * 0.5, size: size * 1.3 };
}
