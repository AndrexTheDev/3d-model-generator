import { PRESETS, GENERATORS, PARAM_DEFS, ICONS, defaultParams, formatValue } from "./params.js";
import { ModelPreview } from "./preview.js";

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

function icon(name, size = 20) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONS[name] || ICONS.cube}"/></svg>`;
}

function storeGet(key, fallback) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch { return fallback; }
}
function storeSet(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ }
}
function storeDel(key) { try { localStorage.removeItem(key); } catch { /* ignore */ } }

function slugify(text) {
  return String(text || "model").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 48) || "model";
}

function debounce(fn, ms = 140) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

function detectRepo() {
  const host = location.hostname;
  const parts = location.pathname.split("/").filter(Boolean);
  if (host.endsWith(".github.io")) {
    const user = host.split(".")[0];
    if (parts.length === 0 || parts[0] === "index.html") return { owner: user, repo: `${user}.github.io` };
    return { owner: user, repo: parts[0] };
  }
  return { owner: "AndrexTheDev", repo: "3d-model-generator" };
}

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const state = {
  generator: "character",
  preset: "medium",
  name: "Demo Hero",
  seed: 42,
  draco: false,
  params: defaultParams("character"),
  mode: "param", // or "glb"
  glbEntry: null,
};

// The 3D preview is a nice-to-have: if WebGL is unavailable (old phone,
// disabled hardware acceleration, …) the rest of the app — customiser,
// recipe, offline + cloud builds — must keep working.
const preview = (() => {
  try {
    return new ModelPreview($("#gl"));
  } catch (err) {
    console.warn("3D preview unavailable:", err);
    const host = $("#gl");
    if (host) {
      const note = document.createElement("p");
      note.className = "preview-unavailable";
      note.textContent = "3D preview is not available on this device/browser — but you can still customise and build below.";
      host.appendChild(note);
    }
    return {
      clip: "idle",
      setParametric() {},
      setClip(clip) { this.clip = clip; },
      setPlaying() {},
      setWireframe() {},
      setAutoRotate() {},
      async loadGLB() { throw new Error("WebGL unavailable"); },
      async loadOBJ() { throw new Error("WebGL unavailable"); },
      async exportGLBBlob() { throw new Error("WebGL unavailable"); },
      captureThumbnail() { return null; },
    };
  }
})();

// ---------------------------------------------------------------------------
// Recipe
// ---------------------------------------------------------------------------
function buildRecipe() {
  return {
    schema_version: 1,
    name: state.name || "Untitled Model",
    generator: state.generator,
    preset: state.preset,
    seed: state.seed,
    draco: Boolean(state.draco),
    animation: { clip: state.params.animation || "idle", fps: 30 },
    params: { ...state.params },
  };
}

function refreshRecipeOut() {
  $("#recipeOut").textContent = JSON.stringify(buildRecipe(), null, 2);
}

function refreshStats() {
  const gen = GENERATORS[state.generator];
  const preset = PRESETS[state.preset];
  if (state.mode === "glb" && state.glbEntry) {
    const e = state.glbEntry;
    $("#modelStats").innerHTML =
      `<span><strong>${escapeHtml(e.name)}</strong></span>` +
      `<span>${escapeHtml(e.generator || "")} · ${escapeHtml(e.preset || "")}</span>` +
      (e.triangles ? `<span>${Number(e.triangles).toLocaleString()} triangles</span>` : "") +
      (e.animations?.length ? `<span>Animation: ${e.animations.map(escapeHtml).join(", ")}</span>` : "");
    return;
  }
  $("#modelStats").innerHTML =
    `<span><strong>${escapeHtml(gen.label)}</strong></span>` +
    `<span>${preset.label} preset · target ≤ ${preset.targetTris.toLocaleString()} triangles</span>` +
    `<span>Clip: <strong>${escapeHtml(state.params.animation || "idle")}</strong></span>` +
    `<span>Seed ${state.seed}</span>`;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function saveDraft() {
  storeSet("modelforge.draft.v1", {
    generator: state.generator, preset: state.preset, name: state.name,
    seed: state.seed, params: state.params,
  });
}

const rebuildPreview = debounce(() => {
  if (state.mode !== "param") return;
  preview.setParametric(state.generator, state.params, state.preset, state.seed);
  preview.setClip(state.params.animation || "idle");
}, 90);

function afterChange() {
  refreshRecipeOut();
  refreshStats();
  saveDraft();
  rebuildPreview();
}

// ---------------------------------------------------------------------------
// Generator picker
// ---------------------------------------------------------------------------
function renderGenerators() {
  const grid = $("#generatorGrid");
  grid.innerHTML = "";
  for (const [key, gen] of Object.entries(GENERATORS)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "generator-btn";
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", String(state.generator === key));
    btn.dataset.generator = key;
    btn.innerHTML = `${icon(gen.icon, 24)}<span>${gen.label}</span>`;
    btn.addEventListener("click", () => selectGenerator(key));
    grid.appendChild(btn);
  }
  $("#generatorBlurb").textContent = GENERATORS[state.generator].blurb;
}

function selectGenerator(key) {
  if (state.generator === key && state.mode === "param") return;
  state.generator = key;
  state.mode = "param";
  state.glbEntry = null;
  state.params = defaultParams(key);
  renderGenerators();
  renderPresets();
  renderParamControls();
  renderClipBar(GENERATORS[key].clips, state.params.animation);
  updateModeUI();
  afterChange();
}

// ---------------------------------------------------------------------------
// Presets
// ---------------------------------------------------------------------------
function renderPresets() {
  const wrap = $("#presetChips");
  wrap.innerHTML = "";
  for (const [key, preset] of Object.entries(PRESETS)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "preset-chip";
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", String(state.preset === key));
    btn.innerHTML = `<span class="preset-name">${preset.label}</span><span class="preset-sub">${preset.sub}</span>`;
    btn.addEventListener("click", () => {
      state.preset = key;
      renderPresets();
      afterChange();
    });
    wrap.appendChild(btn);
  }
  const p = PRESETS[state.preset];
  $("#presetDesc").textContent =
    `${p.label} · ${p.sub} · up to ~${p.targetTris.toLocaleString()} triangles in the final Blender build.`;
}

// ---------------------------------------------------------------------------
// Parameter controls
// ---------------------------------------------------------------------------
function renderParamControls() {
  const host = $("#paramControls");
  host.innerHTML = "";
  const defs = PARAM_DEFS[state.generator] || [];
  const groups = [];
  for (const def of defs) if (!groups.includes(def.group)) groups.push(def.group);
  for (const group of groups) {
    const section = document.createElement("div");
    section.className = "param-group";
    const title = document.createElement("h3");
    title.className = "param-group-title";
    title.textContent = group;
    section.appendChild(title);
    for (const def of defs.filter((d) => d.group === group)) {
      section.appendChild(buildParamRow(def));
    }
    host.appendChild(section);
  }
}

function buildParamRow(def) {
  const row = document.createElement("div");
  row.className = "param-row";
  const id = `param-${def.name}`;
  if (def.kind === "range") {
    const head = document.createElement("div");
    head.className = "param-row-head";
    head.innerHTML = `<label for="${id}">${def.label}</label><span class="param-value" id="${id}-val"></span>`;
    const input = document.createElement("input");
    input.type = "range"; input.id = id;
    input.min = def.min; input.max = def.max; input.step = def.step;
    input.value = state.params[def.name];
    const out = head.querySelector(`#${id}-val`);
    const sync = () => { out.textContent = formatValue(def, state.params[def.name]); };
    sync();
    input.addEventListener("input", () => {
      state.params[def.name] = Number(input.value);
      sync();
      afterChange();
    });
    row.append(head, input);
  } else if (def.kind === "color") {
    row.className = "param-row color-row";
    const label = document.createElement("label");
    label.htmlFor = id; label.textContent = def.label;
    const input = document.createElement("input");
    input.type = "color"; input.id = id; input.value = state.params[def.name];
    const hex = document.createElement("span");
    hex.className = "color-hex"; hex.textContent = state.params[def.name];
    input.addEventListener("input", () => {
      state.params[def.name] = input.value;
      hex.textContent = input.value;
      afterChange();
    });
    row.append(label, input, hex);
  } else if (def.kind === "bool") {
    row.className = "param-row bool-row";
    const head = document.createElement("div");
    head.className = "param-row-head";
    head.innerHTML = `<label for="${id}">${def.label}</label>`;
    const input = document.createElement("input");
    input.type = "checkbox"; input.id = id;
    input.checked = Boolean(state.params[def.name]);
    input.addEventListener("change", () => {
      state.params[def.name] = input.checked;
      afterChange();
    });
    row.append(head, input);
  } else if (def.kind === "select") {
    const head = document.createElement("div");
    head.className = "param-row-head";
    head.innerHTML = `<label for="${id}">${def.label}</label>`;
    const select = document.createElement("select");
    select.id = id;
    for (const opt of def.options) {
      const o = document.createElement("option");
      o.value = opt.value; o.textContent = opt.label;
      if (opt.value === state.params[def.name]) o.selected = true;
      select.appendChild(o);
    }
    select.addEventListener("change", () => {
      state.params[def.name] = select.value;
      afterChange();
    });
    row.append(head, select);
  }
  return row;
}

// ---------------------------------------------------------------------------
// Animation clip bar
// ---------------------------------------------------------------------------
function renderClipBar(clips, active) {
  const bar = $("#clipBar");
  bar.innerHTML = "";
  for (const clip of clips) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "clip-btn";
    btn.setAttribute("role", "radio");
    btn.setAttribute("aria-checked", String(clip === active));
    btn.textContent = clip[0].toUpperCase() + clip.slice(1);
    btn.addEventListener("click", () => {
      $$("#clipBar .clip-btn").forEach((b) => b.setAttribute("aria-checked", "false"));
      btn.setAttribute("aria-checked", "true");
      preview.clip = clip;
      preview.setClip(clip);
      if (state.mode === "param") {
        state.params.animation = clip;
        afterChange();
      }
    });
    bar.appendChild(btn);
  }
}

// ---------------------------------------------------------------------------
// Viewport tools
// ---------------------------------------------------------------------------
let playing = true;
function updatePlayBtn() {
  $("#btnPlay").innerHTML = icon(playing ? "pause" : "play");
  $("#btnPlay").setAttribute("aria-label", playing ? "Pause animation" : "Play animation");
}
$("#btnPlay").addEventListener("click", () => {
  playing = !playing;
  preview.setPlaying(playing);
  updatePlayBtn();
});
$("#btnWire").innerHTML = icon("wire");
$("#btnWire").addEventListener("click", (e) => {
  const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
  e.currentTarget.setAttribute("aria-pressed", String(on));
  preview.setWireframe(on);
});
$("#btnRotate").innerHTML = icon("rotate");
$("#btnRotate").addEventListener("click", (e) => {
  const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
  e.currentTarget.setAttribute("aria-pressed", String(on));
  preview.setAutoRotate(on);
});
$("#btnResetCam").innerHTML = icon("eye");
$("#btnResetCam").addEventListener("click", () => rebuildPreviewNow());
function rebuildPreviewNow() {
  if (state.mode === "param") preview.setParametric(state.generator, state.params, state.preset, state.seed);
  else if (state.glbEntry) loadGLBEntry(state.glbEntry, false);
}
$("#btnBackDesigner").addEventListener("click", () => {
  state.mode = "param";
  state.glbEntry = null;
  updateModeUI();
  renderClipBar(GENERATORS[state.generator].clips, state.params.animation);
  afterChange();
});

function updateModeUI() {
  const isGlb = state.mode === "glb";
  $("#modeBadge").textContent = isGlb ? "Finished model (GLB)" : "Live preview";
  $("#btnBackDesigner").hidden = !isGlb;
}

// ---------------------------------------------------------------------------
// Name / seed / randomise
// ---------------------------------------------------------------------------
$("#modelName").addEventListener("input", (e) => {
  state.name = e.target.value;
  refreshRecipeOut();
  saveDraft();
});
$("#seedInput").addEventListener("change", (e) => {
  const v = parseInt(e.target.value, 10);
  state.seed = Number.isFinite(v) ? Math.abs(v) % 2147483647 : 42;
  e.target.value = state.seed;
  afterChange();
});
$("#btnRandom").innerHTML = icon("dice", 22);
$("#btnRandom").addEventListener("click", randomizeDesign);

const PALETTE = ["#c68863", "#8d5524", "#f1c27d", "#ffdbac", "#4a3220", "#2b211c", "#d94f30", "#3f7fbf", "#57a773", "#7a5fd0", "#e03a4e", "#e8e8e8", "#2e3440", "#b03030", "#2050a0", "#f2c14e"];
function randomizeDesign() {
  state.seed = Math.floor(Math.random() * 1000000);
  $("#seedInput").value = state.seed;
  const defs = PARAM_DEFS[state.generator] || [];
  for (const def of defs) {
    if (def.kind === "range") {
      const mid = (def.min + def.max) / 2;
      const span = (def.max - def.min) * 0.32;
      let v = mid + (Math.random() * 2 - 1) * span;
      v = Math.max(def.min, Math.min(def.max, v));
      state.params[def.name] = def.step >= 1 ? Math.round(v) : Math.round(v / def.step) * def.step;
    } else if (def.kind === "select") {
      state.params[def.name] = def.options[Math.floor(Math.random() * def.options.length)].value;
    } else if (def.kind === "color") {
      state.params[def.name] = PALETTE[Math.floor(Math.random() * PALETTE.length)];
    }
  }
  renderParamControls();
  afterChange();
}

// ---------------------------------------------------------------------------
// Recipe download / copy
// ---------------------------------------------------------------------------
function downloadRecipe() {
  const blob = new Blob([JSON.stringify(buildRecipe(), null, 2) + "\n"], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${slugify(state.name)}.recipe.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
$("#btnDownloadRecipe").addEventListener("click", downloadRecipe);
$("#btnDownloadRecipe2").addEventListener("click", downloadRecipe);
$("#btnCopyRecipe").addEventListener("click", async () => {
  const text = JSON.stringify(buildRecipe(), null, 2);
  try {
    await navigator.clipboard.writeText(text);
    setStatus("Recipe copied to clipboard.", "ok");
  } catch {
    setStatus("Copy failed — open “Recipe preview” and copy manually.", "error");
  }
});

// ---------------------------------------------------------------------------
// GitHub token + dispatch
// ---------------------------------------------------------------------------
const GH_KEY = "modelforge.gh.v1";
function loadGhSettings() {
  const saved = storeGet(GH_KEY, null) || {};
  const detected = detectRepo();
  return {
    owner: saved.owner || detected.owner || "",
    repo: saved.repo || detected.repo || "",
    token: saved.token || "",
  };
}
let gh = loadGhSettings();

function refreshGhUI() {
  $("#ghOwner").value = gh.owner;
  $("#ghRepo").value = gh.repo;
  $("#ghToken").value = gh.token;
  const connected = Boolean(gh.token);
  const badge = $("#tokenState");
  badge.textContent = connected ? "connected in this browser" : "not connected";
  badge.classList.toggle("connected", connected);
  $("#btnDispatch").disabled = false;
  const base = `https://github.com/${gh.owner}/${gh.repo}`;
  $("#requestsLink").href = `${base}/tree/main/requests`;
}
$("#btnSaveToken").addEventListener("click", () => {
  gh = {
    owner: $("#ghOwner").value.trim(),
    repo: $("#ghRepo").value.trim(),
    token: $("#ghToken").value.trim(),
  };
  storeSet(GH_KEY, gh);
  refreshGhUI();
  setStatus(gh.token ? "GitHub connected (in this browser only). You can now build with one tap." : "Token cleared.", gh.token ? "ok" : "");
});
$("#btnClearToken").addEventListener("click", () => {
  gh = { ...detectRepo(), token: "" };
  storeDel(GH_KEY);
  refreshGhUI();
  setStatus("Token removed from this browser.", "");
});

function setStatus(msg, kind = "") {
  const el = $("#buildStatus");
  el.textContent = msg;
  el.className = `build-status ${kind}`.trim();
}

async function latestRunId(owner, repo) {
  try {
    const res = await fetch(`https://api.github.com/repos/${owner}/${repo}/actions/workflows/generate.yml/runs?per_page=1`);
    if (!res.ok) return null;
    const data = await res.json();
    return data.workflow_runs?.[0];
  } catch { return null; }
}

let pollTimer = null;
function pollRun(owner, repo, prevId) {
  clearInterval(pollTimer);
  let tries = 0;
  pollTimer = setInterval(async () => {
    tries++;
    const run = await latestRunId(owner, repo);
    if (run && run.id !== prevId) {
      $("#buildRunLine").hidden = false;
      $("#buildRunLink").href = run.html_url;
      if (run.status !== "completed") {
        setStatus(`Build #${run.id} is ${run.status}… this usually takes 2–5 minutes.`, "");
      } else {
        clearInterval(pollTimer);
        if (run.conclusion === "success") {
          setStatus("Build finished! Refresh the gallery below to see your model.", "ok");
          loadGallery();
        } else {
          setStatus(`Build ended with “${run.conclusion}”. Open the run link to see the log.`, "error");
        }
      }
    }
    if (tries > 60) clearInterval(pollTimer);
  }, 8000);
}

$("#chkDraco").addEventListener("change", (e) => {
  state.draco = e.target.checked;
  storeSet("modelforge.draco.v1", state.draco);
  refreshRecipeOut();
});

$("#btnDispatch").addEventListener("click", async () => {
  gh = {
    owner: $("#ghOwner").value.trim() || gh.owner,
    repo: $("#ghRepo").value.trim() || gh.repo,
    token: $("#ghToken").value.trim(),
  };
  if (!gh.owner || !gh.repo) {
    $("#tokenDetails").open = true;
    setStatus("Please set the repository owner/name in the GitHub connection section first.", "error");
    return;
  }
  if (!gh.token) {
    $("#tokenDetails").open = true;
    setStatus("No token saved yet — add your fine-grained token above (30 seconds), or use the manual build steps below.", "error");
    return;
  }
  storeSet(GH_KEY, gh);
  refreshGhUI();
  setStatus("Starting build on GitHub Actions…", "");
  const prev = await latestRunId(gh.owner, gh.repo);
  const recipe = buildRecipe();
  try {
    const res = await fetch(`https://api.github.com/repos/${gh.owner}/${gh.repo}/actions/workflows/generate.yml/dispatches`, {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${gh.token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        ref: "main",
        inputs: {
          name: recipe.name,
          generator: recipe.generator,
          preset: recipe.preset,
          seed: String(recipe.seed),
          animation: recipe.animation.clip,
          params_json: JSON.stringify(recipe.params),
          draco: String(Boolean(recipe.draco)),
          publish: "true",
        },
      }),
    });
    if (res.status === 204) {
      setStatus("Build triggered! Watching for the run…", "");
      $("#buildRunLine").hidden = false;
      $("#buildRunLink").href = `https://github.com/${gh.owner}/${gh.repo}/actions/workflows/generate.yml`;
      pollRun(gh.owner, gh.repo, prev?.id || null);
    } else {
      const data = await res.json().catch(() => ({}));
      if (res.status === 401 || res.status === 403) {
        setStatus("GitHub rejected the token (401/403). Check the token is fine-grained, belongs to this repo, and has Actions + Contents read/write.", "error");
      } else if (res.status === 404) {
        setStatus(`Workflow not found at ${gh.owner}/${gh.repo} — make sure this site is served from that repository and generate.yml exists on main.`, "error");
      } else {
        setStatus(`GitHub returned ${res.status}${data.message ? `: ${data.message}` : ""}.`, "error");
      }
      $("#tokenDetails").open = true;
    }
  } catch {
    setStatus("Network error while contacting GitHub. Check your connection and try again.", "error");
  }
});

// ---------------------------------------------------------------------------
// Saved designs (localStorage)
// ---------------------------------------------------------------------------
function loadSaved() {
  return storeGet("modelforge.saved.v1", []);
}
function renderSaved() {
  const list = $("#savedList");
  const saved = loadSaved();
  list.innerHTML = "";
  $("#savedEmpty").style.display = saved.length ? "none" : "";
  for (const item of saved) {
    const li = document.createElement("li");
    li.className = "saved-item";
    const nameBox = document.createElement("div");
    nameBox.className = "saved-name";
    nameBox.innerHTML = `<strong>${escapeHtml(item.recipe.name)}</strong><span>${escapeHtml(GENERATORS[item.recipe.generator]?.label || item.recipe.generator)} · ${escapeHtml(item.recipe.preset)} · seed ${escapeHtml(String(item.recipe.seed ?? ""))}</span>`;
    const loadBtn = document.createElement("button");
    loadBtn.type = "button"; loadBtn.className = "btn small"; loadBtn.textContent = "Load";
    loadBtn.addEventListener("click", () => applyRecipe(item.recipe));
    const delBtn = document.createElement("button");
    delBtn.type = "button"; delBtn.className = "btn small ghost"; delBtn.setAttribute("aria-label", "Delete design");
    delBtn.innerHTML = icon("trash", 17);
    delBtn.addEventListener("click", () => {
      storeSet("modelforge.saved.v1", loadSaved().filter((s) => s.id !== item.id));
      renderSaved();
    });
    li.append(nameBox, loadBtn, delBtn);
    list.appendChild(li);
  }
}
// Only known parameters, clamped to their UI ranges — imported recipes and
// restored drafts are untrusted input, exactly like on the Blender side.
function sanitizeParams(generator, params) {
  const out = { ...defaultParams(generator) };
  if (!params || typeof params !== "object") return out;
  for (const def of PARAM_DEFS[generator] || []) {
    if (!(def.name in params)) continue;
    const v = params[def.name];
    if (def.kind === "range") {
      const n = Number(v);
      if (Number.isFinite(n)) out[def.name] = Math.max(def.min, Math.min(def.max, n));
    } else if (def.kind === "color") {
      if (typeof v === "string" && /^#[0-9a-f]{6}$/i.test(v)) out[def.name] = v.toLowerCase();
    } else if (def.kind === "bool") {
      if (typeof v === "boolean") out[def.name] = v;
    } else if (def.kind === "select") {
      if (def.options.some((o) => o.value === v)) out[def.name] = v;
    }
  }
  return out;
}

function applyRecipe(recipe) {
  state.generator = GENERATORS[recipe.generator] ? recipe.generator : "character";
  state.preset = PRESETS[recipe.preset] ? recipe.preset : "medium";
  state.name = recipe.name || "Untitled";
  state.seed = recipe.seed ?? 42;
  state.params = sanitizeParams(state.generator, recipe.params);
  if (recipe.animation?.clip) state.params.animation = recipe.animation.clip;
  if (recipe.generator && GENERATORS[state.generator] && !GENERATORS[state.generator].clips.includes(state.params.animation)) {
    state.params.animation = GENERATORS[state.generator].clips[0];
  }
  $("#modelName").value = state.name;
  $("#seedInput").value = state.seed;
  state.mode = "param"; state.glbEntry = null;
  renderGenerators(); renderPresets(); renderParamControls();
  renderClipBar(GENERATORS[state.generator].clips, state.params.animation);
  updateModeUI();
  afterChange();
}
$("#btnSaveDesign").addEventListener("click", () => {
  const saved = loadSaved();
  saved.unshift({ id: `${Date.now()}`, recipe: buildRecipe() });
  storeSet("modelforge.saved.v1", saved.slice(0, 30));
  renderSaved();
  setStatus("Design saved in this browser.", "ok");
});

// ---------------------------------------------------------------------------
// On-device models (offline mode): IndexedDB gallery, local GLB build,
// importing the user's own files (.glb/.gltf/.obj/.json). Everything here
// uses only this device — no GitHub, no server, no account.
// ---------------------------------------------------------------------------
const LOCAL_DB = "modelforge-local";

function idbOpen() {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in window)) { reject(new Error("IndexedDB unavailable")); return; }
    const req = indexedDB.open(LOCAL_DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore("models", { keyPath: "id" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
async function idbAll() {
  const db = await idbOpen();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("models", "readonly").objectStore("models").getAll();
    tx.onsuccess = () => resolve(tx.result || []);
    tx.onerror = () => reject(tx.error);
  });
}
async function idbRun(mode, run) {
  const db = await idbOpen();
  return new Promise((resolve, reject) => {
    const tx = db.transaction("models", mode);
    run(tx.objectStore("models"));
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error("IndexedDB aborted"));
  });
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

async function saveLocalModel(blob, name, kind, thumb = null) {
  const item = {
    id: `local-${Date.now()}-${Math.floor(Math.random() * 1e6)}`,
    name: name || "Untitled",
    kind, // "glb" | "obj"
    blob,
    bytes: blob.size,
    thumb: typeof thumb === "string" && thumb.length < 300000 ? thumb : null,
    created_at: new Date().toISOString(),
  };
  try { await idbRun("readwrite", (s) => s.put(item)); } catch { /* storage blocked/full: download still happened */ }
  renderLocalGallery();
  return item;
}

async function renderLocalGallery() {
  const grid = $("#localGalleryGrid");
  if (!grid) return;
  let items = [];
  try { items = await idbAll(); } catch { items = []; }
  items.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  grid.innerHTML = "";
  $("#localGalleryEmpty").hidden = items.length > 0;
  for (const item of items) {
    const card = document.createElement("article");
    card.className = "model-card";
    card.innerHTML = `
      ${item.thumb ? `<img class="card-thumb" src="${escapeHtml(item.thumb)}" alt="" loading="lazy">` : ""}
      <div class="model-card-top">
        <span class="model-card-icon">${icon("cube", 22)}</span>
        <h3>${escapeHtml(item.name)}</h3>
      </div>
      <div class="badges">
        <span class="badge local">On this device</span>
        <span class="badge preset">${escapeHtml(item.kind === "obj" ? "OBJ import" : "GLB")}</span>
      </div>
      <p class="meta">${formatBytes(item.bytes)} · ${String(item.created_at || "").slice(0, 10)}</p>`;
    const actions = document.createElement("div");
    actions.className = "actions";
    const viewBtn = document.createElement("button");
    viewBtn.type = "button"; viewBtn.className = "btn small primary"; viewBtn.textContent = "View 3D";
    viewBtn.addEventListener("click", () => loadLocalModel(item));
    const dl = document.createElement("a");
    dl.className = "btn small";
    dl.download = `${slugify(item.name)}.${item.kind === "obj" ? "obj" : "glb"}`;
    dl.addEventListener("click", (e) => { e.preventDefault(); downloadBlob(item.blob, dl.download); });
    dl.innerHTML = `${icon("download", 16)} File`;
    const delBtn = document.createElement("button");
    delBtn.type = "button"; delBtn.className = "btn small ghost"; delBtn.setAttribute("aria-label", "Delete from this device");
    delBtn.innerHTML = icon("trash", 16);
    delBtn.addEventListener("click", async () => {
      try { await idbRun("readwrite", (s) => s.delete(item.id)); } catch { /* ignore */ }
      renderLocalGallery();
    });
    actions.append(viewBtn, dl, delBtn);
    card.appendChild(actions);
    grid.appendChild(card);
  }
}

function showPreviewTab() {
  document.body.dataset.tab = "preview";
  $$(".mobile-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === "preview")));
  $("#panel-preview").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function loadLocalModel(item) {
  state.mode = "glb";
  state.glbEntry = { name: item.name, generator: "", preset: item.kind === "obj" ? "OBJ import" : "GLB (offline)", animations: [] };
  updateModeUI();
  $("#modeBadge").textContent = "Loading…";
  $("#viewportLoading").hidden = false;
  const url = URL.createObjectURL(item.blob);
  try {
    const names = item.kind === "obj" ? await preview.loadOBJ(url) : await preview.loadGLB(url);
    $("#modeBadge").textContent = "Finished model (GLB)";
    state.glbEntry.animations = names;
    renderClipBar(names, preview.clip);
    if (names.includes(preview.clip)) preview.setClip(preview.clip);
    refreshStats();
    showPreviewTab();
  } catch (err) {
    console.error(err);
    $("#modeBadge").textContent = "Load failed";
    setStatus("Could not load that model on this device.", "error");
  } finally {
    $("#viewportLoading").hidden = true;
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
}

// Build a real .glb on this device (Three.js GLTFExporter + baked animation).
// Works completely offline; the Blender/GitHub Actions build remains the
// optional high-quality path.
$("#btnBuildOffline").addEventListener("click", async () => {
  const btn = $("#btnBuildOffline");
  btn.disabled = true;
  setStatus("Building .glb on this device…", "");
  try {
    const thumb = preview.captureThumbnail();
    const blob = await preview.exportGLBBlob();
    const name = state.mode === "param" ? (state.name || "Untitled Model") : (state.glbEntry?.name || state.name || "Model");
    await saveLocalModel(blob, name, "glb", thumb);
    downloadBlob(blob, `${slugify(name)}.glb`);
    setStatus(`Built “${name}” offline as .glb (${formatBytes(blob.size)}) — downloaded and saved on this device. No GitHub Actions needed.`, "ok");
  } catch (err) {
    console.error(err);
    setStatus("Offline build failed in this browser (WebGL required). You can still use the Blender build below.", "error");
  } finally {
    btn.disabled = false;
  }
});

// Build Low + Medium + High offline in one go (downloads + local gallery).
// Browsers may ask for multiple-download permission; the files are always
// kept in the on-device gallery regardless.
$("#btnBuildAllPresets").addEventListener("click", async () => {
  if (state.mode !== "param") {
    setStatus("You are viewing a finished model — go “Back to designer preview” to build presets.", "error");
    return;
  }
  const btn = $("#btnBuildAllPresets");
  btn.disabled = true;
  const originalPreset = state.preset;
  try {
    for (const preset of ["low", "medium", "high"]) {
      setStatus(`Building ${preset} preset on this device…`, "");
      preview.setParametric(state.generator, state.params, preset, state.seed);
      preview.setClip(state.params.animation || "idle");
      await new Promise((r) => setTimeout(r, 150));
      const thumb = preview.captureThumbnail();
      const blob = await preview.exportGLBBlob();
      const label = `${state.name || "Untitled Model"} (${preset})`;
      await saveLocalModel(blob, label, "glb", thumb);
      downloadBlob(blob, `${slugify(state.name)}-${preset}.glb`);
    }
    setStatus("Built Low, Medium and High presets offline — downloaded and saved on this device.", "ok");
  } catch (err) {
    console.error(err);
    setStatus("Multi-preset offline build failed in this browser (WebGL required).", "error");
  } finally {
    btn.disabled = false;
    preview.setParametric(state.generator, state.params, originalPreset, state.seed);
    preview.setClip(state.params.animation || "idle");
  }
});

// --- Import the user's own files from this device ---------------------------
async function importLocalFile(file) {
  if (!file) return;
  const lower = file.name.toLowerCase();
  setStatus(`Opening “${file.name}” from this device…`, "");
  try {
    if (lower.endsWith(".json")) {
      const recipe = JSON.parse(await file.text());
      applyRecipe(recipe);
      setStatus(`Recipe “${recipe.name || file.name}” loaded into the designer.`, "ok");
      document.body.dataset.tab = "customize";
      $$(".mobile-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === "customize")));
      return;
    }
    const isObj = lower.endsWith(".obj");
    if (!isObj && !lower.endsWith(".glb") && !lower.endsWith(".gltf")) {
      setStatus("Unsupported file. Please choose a .glb, .gltf, .obj model or a recipe .json.", "error");
      return;
    }
    const url = URL.createObjectURL(file);
    state.mode = "glb";
    state.glbEntry = null;
    updateModeUI();
    $("#viewportLoading").hidden = false;
    try {
      const names = isObj ? await preview.loadOBJ(url) : await preview.loadGLB(url);
      $("#modeBadge").textContent = isObj ? "Imported model" : "Finished model (GLB)";
      renderClipBar(names, preview.clip);
      if (names.includes(preview.clip)) preview.setClip(preview.clip);
      const prettyName = file.name.replace(/\.[^.]+$/, "");
      state.glbEntry = { name: prettyName, generator: "", preset: isObj ? "OBJ import" : "GLB import", animations: names };
      refreshStats();
      await saveLocalModel(file, prettyName, isObj ? "obj" : "glb", preview.captureThumbnail());
      showPreviewTab();
      setStatus(`“${file.name}” loaded and saved under “On this device”.`, "ok");
    } finally {
      $("#viewportLoading").hidden = true;
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    }
  } catch (err) {
    console.error(err);
    setStatus("Could not open that file. Supported: .glb, .gltf, .obj and recipe .json (.gltf with external .bin/textures must be loaded from a folder/URL).", "error");
  }
}
$("#btnImportFile").addEventListener("click", () => $("#importFileInput").click());
$("#importFileInput").addEventListener("change", (e) => {
  const f = e.target.files && e.target.files[0];
  e.target.value = "";
  importLocalFile(f);
});
// Drag & drop onto the preview (and suppress browser navigation elsewhere).
const viewportEl = $("#viewport");
["dragenter", "dragover"].forEach((ev) => viewportEl.addEventListener(ev, (e) => {
  e.preventDefault();
  viewportEl.classList.add("drag-active");
}));
["dragleave", "drop"].forEach((ev) => viewportEl.addEventListener(ev, (e) => {
  e.preventDefault();
  viewportEl.classList.remove("drag-active");
}));
viewportEl.addEventListener("drop", (e) => {
  const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
  importLocalFile(f);
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

// Shareable design links: the whole recipe rides in the URL hash
// (#recipe=<base64url>) — no account or server involved, works offline.
function encodeRecipeLink(recipe) {
  const json = JSON.stringify(recipe);
  const b64 = btoa(unescape(encodeURIComponent(json)));
  return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function decodeRecipeLink(s) {
  const b64 = s.replace(/-/g, "+").replace(/_/g, "/");
  const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
  return JSON.parse(decodeURIComponent(escape(atob(padded))));
}
$("#btnShareDesign").addEventListener("click", async () => {
  const url = `${location.origin}${location.pathname}#recipe=${encodeRecipeLink(buildRecipe())}`;
  try {
    await navigator.clipboard.writeText(url);
    setStatus("Design link copied — anyone opening it sees this exact model.", "");
  } catch {
    history.replaceState(null, "", `#recipe=${encodeRecipeLink(buildRecipe())}`);
    setStatus("Link is in the address bar — copy it from there.", "");
  }
});
function applyRecipeFromHash() {
  const m = location.hash.match(/recipe=([A-Za-z0-9_-]+)/);
  if (!m) return false;
  try {
    const recipe = decodeRecipeLink(m[1]);
    if (recipe && typeof recipe === "object" && "generator" in recipe) {
      applyRecipe(recipe);
      return true;
    }
  } catch { /* malformed link — fall through to the draft/default */ }
  return false;
}

// Reset the current design to this generator's defaults.
$("#btnResetDesign").addEventListener("click", () => {
  state.mode = "param";
  state.glbEntry = null;
  state.params = defaultParams(state.generator);
  renderParamControls();
  renderClipBar(GENERATORS[state.generator].clips, state.params.animation);
  updateModeUI();
  afterChange();
  setStatus("Design reset to defaults.", "");
});

// ---------------------------------------------------------------------------
// Gallery
// ---------------------------------------------------------------------------
function formatBytes(bytes) {
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

async function loadGallery() {
  const grid = $("#galleryGrid");
  grid.innerHTML = "";
  let entries = [];
  try {
    const res = await fetch("models/index.json", { cache: "no-store" });
    if (res.ok) {
      const data = await res.json();
      if (Array.isArray(data)) entries = data;
    }
  } catch { /* offline / not deployed yet */ }
  $("#galleryEmpty").hidden = entries.length > 0;
  for (const entry of entries) {
    const gen = GENERATORS[entry.generator];
    const card = document.createElement("article");
    card.className = "model-card";
    const metaBits = [];
    if (entry.triangles) metaBits.push(`${Number(entry.triangles).toLocaleString()} triangles`);
    if (entry.bytes) metaBits.push(formatBytes(entry.bytes));
    if (entry.animations?.length) metaBits.push(`Animation: ${entry.animations.join(", ")}`);
    if (entry.created_at) metaBits.push(entry.created_at.slice(0, 10));
    card.innerHTML = `
      ${entry.thumbnail ? `<img class="card-thumb" src="${escapeHtml(entry.thumbnail)}" alt="" loading="lazy">` : ""}
      <div class="model-card-top">
        <span class="model-card-icon">${icon(gen?.icon || "cube", 22)}</span>
        <h3>${escapeHtml(entry.name || entry.id)}</h3>
      </div>
      <div class="badges">
        <span class="badge">${escapeHtml(gen?.label || entry.generator || "model")}</span>
        ${entry.preset ? `<span class="badge preset">${escapeHtml(entry.preset)}</span>` : ""}
        ${entry.draco ? `<span class="badge local">Draco</span>` : ""}
      </div>
      <p class="meta">${metaBits.map(escapeHtml).join(" · ")}</p>`;
    const actions = document.createElement("div");
    actions.className = "actions";
    const viewBtn = document.createElement("button");
    viewBtn.type = "button"; viewBtn.className = "btn small primary"; viewBtn.textContent = "View 3D";
    viewBtn.addEventListener("click", () => loadGLBEntry(entry, true));
    const dl = document.createElement("a");
    dl.className = "btn small";
    dl.href = entry.glb;
    dl.download = `${entry.id}.glb`;
    dl.innerHTML = `${icon("download", 16)} GLB`;
    actions.append(viewBtn, dl);
    card.appendChild(actions);
    grid.appendChild(card);
  }
}
$("#btnRefreshGallery").addEventListener("click", () => { loadGallery(); renderLocalGallery(); });

async function loadGLBEntry(entry, scroll) {
  state.mode = "glb";
  state.glbEntry = entry;
  updateModeUI();
  $("#modeBadge").textContent = "Loading…";
  $("#viewportLoading").hidden = false;
  try {
    const names = await preview.loadGLB(entry.glb);
    $("#modeBadge").textContent = "Finished model (GLB)";
    if (names.length) {
      renderClipBar(names, preview.clip);
      if (names.includes(preview.clip)) preview.setClip(preview.clip);
    } else {
      renderClipBar([], null);
    }
    refreshStats();
    if (scroll) {
      document.body.dataset.tab = "preview";
      $$(".mobile-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === "preview")));
      $("#panel-preview").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  } catch (err) {
    $("#modeBadge").textContent = "Load failed";
    setStatus("Could not load the GLB file. Check your connection and try again.", "error");
    console.error(err);
  } finally {
    $("#viewportLoading").hidden = true;
  }
}

// ---------------------------------------------------------------------------
// Mobile tabs
// ---------------------------------------------------------------------------
$$(".mobile-tabs button").forEach((btn) => {
  btn.innerHTML = `${icon(btn.querySelector("[data-icon]")?.dataset.icon || "cube", 22)}${btn.textContent.trim()}`;
  btn.addEventListener("click", () => {
    document.body.dataset.tab = btn.dataset.tab;
    $$(".mobile-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
});
$$("[data-icon]").forEach((el) => { el.innerHTML = icon(el.dataset.icon); });

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------
function init() {
  if (applyRecipeFromHash()) {
    $("#modelName").value = state.name;
    $("#seedInput").value = state.seed;
    $("#btnRandom").innerHTML = icon("dice", 22);
    const resetBtn0 = $("#btnResetDesign");
    resetBtn0.innerHTML = `${icon("rotate", 16)} ${resetBtn0.textContent.trim()}`;
    state.draco = storeGet("modelforge.draco.v1", false) === true;
    $("#chkDraco").checked = state.draco;
    updatePlayBtn();
    refreshGhUI();
    renderSaved();
    refreshRecipeOut();
    refreshStats();
    preview.setParametric(state.generator, state.params, state.preset, state.seed);
    preview.setClip(state.params.animation || "idle");
    loadGallery();
    renderLocalGallery();
    initServiceWorker();
    return;
  }
  const draft = storeGet("modelforge.draft.v1", null);
  if (draft && GENERATORS[draft.generator]) {
    state.generator = draft.generator;
    state.preset = PRESETS[draft.preset] ? draft.preset : "medium";
    state.name = draft.name || "Demo Hero";
    state.seed = draft.seed ?? 42;
    state.params = sanitizeParams(state.generator, draft.params);
  }
  $("#modelName").value = state.name;
  $("#seedInput").value = state.seed;
  $("#btnRandom").innerHTML = icon("dice", 22);
  const resetBtn = $("#btnResetDesign");
  resetBtn.innerHTML = `${icon("rotate", 16)} ${resetBtn.textContent.trim()}`;
  const shareBtn = $("#btnShareDesign");
  if (shareBtn) shareBtn.innerHTML = `${icon("link", 16)} ${shareBtn.textContent.trim()}`;
  state.draco = storeGet("modelforge.draco.v1", false) === true;
  $("#chkDraco").checked = state.draco;
  updatePlayBtn();
  renderGenerators();
  renderPresets();
  renderParamControls();
  renderClipBar(GENERATORS[state.generator].clips, state.params.animation || "idle");
  refreshGhUI();
  renderSaved();
  refreshRecipeOut();
  refreshStats();
  preview.setParametric(state.generator, state.params, state.preset, state.seed);
  preview.setClip(state.params.animation || "idle");
  loadGallery();
  renderLocalGallery();
  // Offline shell: after the first visit the whole app (incl. the vendored
  // three.js engine) is cached by the service worker and works offline.
  initServiceWorker();
}

// --- Service worker: offline shell + update prompt ------------------------
// The SW precaches the app shell. When a newer version is waiting we show a
// small banner instead of activating it silently, so nobody loses an
// in-progress design to a surprise reload.
let swUpdateWired = false;
let swRefreshing = false;

function showSwUpdateBanner(registration) {
  const banner = $("#swUpdateBanner");
  if (!banner) return;
  banner.hidden = false;
  if (swUpdateWired) return;
  swUpdateWired = true;
  const btn = $("#swUpdateButton");
  if (btn) {
    btn.addEventListener("click", () => {
      if (registration.waiting) {
        registration.waiting.postMessage({ type: "SKIP_WAITING" });
      }
      banner.hidden = true;
    });
  }
  const dismiss = $("#swUpdateDismiss");
  if (dismiss) dismiss.addEventListener("click", () => { banner.hidden = true; });
}

function initServiceWorker() {
  if (!("serviceWorker" in navigator) || !/^https?:$/.test(location.protocol)) return;
  // Only reload on controllerchange when this page was already controlled
  // (i.e. an update took over) — not on the very first install's claim.
  const hadController = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (swRefreshing || !hadController) return;
    swRefreshing = true;
    location.reload();
  });
  navigator.serviceWorker.register("sw.js").then((registration) => {
    if (registration.waiting) showSwUpdateBanner(registration);
    registration.addEventListener("updatefound", () => {
      const worker = registration.installing;
      if (!worker) return;
      worker.addEventListener("statechange", () => {
        // "installed" + an existing controller = update waiting (not first install).
        if (worker.state === "installed" && navigator.serviceWorker.controller) {
          showSwUpdateBanner(registration);
        }
      });
    });
  }).catch(() => { /* http/file contexts */ });
}

init();
