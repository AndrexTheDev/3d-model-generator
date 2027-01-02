# Pipeline research & design decisions

This document records how the pipeline was chosen: which free components were
evaluated, what was rejected and why, and the measured budgets behind the
quality presets. It is the “why” companion to the [README](../README.md).

## 1. Requirements distilled

1. **Zero recurring cost.** Everything must run on free tiers forever:
   GitHub Actions (CI + release binaries) + open-source tools. There is
   no hosted deployment — see §10.44 (this item originally named GitHub
   Pages hosting; the decision was reversed in favour of the desktop
   application).
2. **Desktop-app-first (formerly phone-first).** The product is a Windows
   desktop app with a Linux/Windows headless CLI (§10.39/§10.44). The
   original phone-first rationale (phone produces a recipe, CI builds)
   still shapes the recipe contract and the token-based CI dispatch,
   but the phone browser is no longer a supported primary surface.
3. **Characters first**, but vehicles/props/vegetation with the same system.
4. **Animation included**, redistributable, no external mocap dependency.
5. **Deterministic & reproducible**: same recipe ⇒ same model, offline,
   with pinned tool versions. No runtime downloads of unpinned asset packs.
6. **Glossy glTF (GLB) output**: the one format every engine/viewer reads,
   with embedded PBR textures and skeletal animation.

## 2. Component evaluation

### 2.1 Modelling core — Blender (chosen)

Blender is the only free tool that combines a stable Python API, headless
batch mode (`blender --background --factory-startup --python …`), a built-in
Khronos glTF exporter, subdivision/bevel/animation, and ~380 MB portable
Linux tarballs that run on a bare GitHub runner. CPU-only background mode is
exactly what a 2-core free runner offers.

Rejected alternatives:

| Option | Why not |
|---|---|
| three.js-only procedural modelling in the browser | Fast preview, but weak topology control, no real subdivision/bevel/weight painting, models would be preview-quality. (Used in this project *as the preview*, not the builder.) |
| Godot/Unity editor-side generation | Ties assets to one engine; still needs a modeller underneath. |
| Paid generators (Meshy, Tripo, CSM, …) | Per-point API fees violate “everything free”; outputs are opaque and hard to re-parameterise. |
| Hosted “avatar creator” services | Accounts/API keys, service shutdowns (several already happened), no animation rig control. |

### 2.2 Characters — custom parametric humanoid (chosen), MPFB2 (future)

**MPFB 2 / MakeHuman** was evaluated seriously: it is a free parametric human
generator for Blender (code GPLv3, core assets CC0), with age/weight/muscle
sliders, Rigify/game-engine rigs and a real asset library (skins, hair,
clothes). For photoreal-ish humans it is clearly stronger than a from-scratch
builder.

It was **not** made the default backend because:

- The useful asset packs (skins, eyes, clothes, hair) are *separate downloads*
  with their own URLs/versions; pinning + caching them in CI adds a fragile
  supply chain and ~hundreds of MB per cold build.
- Its in-Blender API optimises for interactive use; driving it fully
  headless (asset loading, material choices, rig selection per recipe) is a
  project of its own.
- Our own generator must exist anyway for robots (same skeleton/animation
  core), creatures, cars and props, so the marginal cost of a parametric
  humanoid built on shared utilities is low, fully deterministic, and has
  zero external assets.

**Decision:** ship the built-in humanoid now; design the recipe interface so
an MPFB2 backend can be added later behind `generator: character` v2 without
changing the website or workflows (see §9).

**Mixamo** animations were rejected: they require an Adobe account, are
licensed for in-engine use but not for redistribution as standalone assets,
and would make every build depend on scraped files. All clips here are
keyframed procedurally from sine cycles (walk/run/wave/jump/dance/…), which
is licence-clean, tiny, and parameterisable (speed/strength follow the rig).

### 2.3 Format — binary glTF (chosen)

FBX is Autodesk-controlled, OBJ carries no skinning/animation/materials;
glTF 2.0 is open, carries skins + animation clips + PBR textures in one
`.glb`, and exports natively from Blender. The built-in exporter (with
“Apply Modifiers”) is used with `export_animation_mode=ACTIONS` so the clip
you selected is the clip in the file.

### 2.4 Textures — generated PBR images (chosen)

Blender procedural shader graphs (Noise/Voronoi) **do not export to glTF** —
they silently become flat colour. The pipeline therefore generates packed
image textures (albedo always; roughness + tangent-space normal maps on
Medium+) procedurally in numpy at build time:

- skin: low-frequency blotches + freckle speckle over the base tone;
- fabric/leather: woven sine pattern + noise;
- metal: anisotropic streak noise; rock/bark/leaf: fractal value noise.

Images are created through `bpy.data.images`, packed into the `.blend`, and
embedded in the GLB. Pitfall found during development: in Blender 5.0,
setting `colorspace_settings.name = "Non-Color"` **after** writing pixels
re-converts and zeroes the buffer (black normal maps on Medium+). The
colorspace is now set *before* `foreach_set`.

### 2.5 Skinning — analytic weights (chosen)

Auto-weights (`bpy.ops.object.parent_set(type='ARMATURE_AUTO')`) are
non-deterministic across topology tweaks and need heat/voxel helpers.
Instead, weights are computed from distance-to-bone-segment falloffs
(Gaussian, top-4 influences, normalised) — deterministic, fast, and identical
in CI and locally.

Two weight regimes emerged from render testing:

- **Blended** (distance falloff) for continuous volumes that span joints:
  torso, head/neck, pelvis, creature body, tails, and **cloth tubes that
  pass through a joint** (trousers/sleeves as one tube hip→knee→ankle).
- **Sole-bone** for discrete limb segments (thigh, shin, forearm…): bone
  origins sit exactly at the joints, so a segment welded 100 % to its own
  bone stays attached when bent, and a joint sphere (blended 50/50) hides
  the seam. Mixing blended weights into separate capped shells caused the
  classic “shell stayed behind while the limb swung” artefact.

### 2.6 Rendering in CI — none (chosen)

Free runners have no GPU; EEVEE needs a GL context. Rendering previews in CI
would be slow/fragile for zero asset benefit. Instead CI *structurally
validates* the GLB (container, accessors, skins, JOINTS/WEIGHTS, animation
durations, material assignment) and the website’s three.js viewer is the
visual check. Locally, `tools/render_preview.py` renders Cycles-on-CPU stills
for QA (this is how the generators were visually debugged).

### 2.7 Triggering builds from a static site

GitHub Pages is static-only, so three options exist:

| Option | Verdict |
|---|---|
| **Fine-grained PAT in the browser** → `workflow_dispatch` | **Chosen (one-tap).** Token scoped to this repo only (`Actions: RW`, `Contents: RW`), stored in `localStorage`, sent only to `api.github.com`. Standard practice for static-site CI buttons. |
| **Push a recipe file** (`requests/*.json`) | **Chosen (fallback).** Zero credentials; the user uploads via GitHub’s web UI. Slightly more clicks. |
| `repository_dispatch` / GitHub App / external service | Still needs a token or a paid/hosted middleman; rejected. |

Publishing back to the site: the workflow commits `docs/models/…` with the
built-in `GITHUB_TOKEN` and then runs the Pages deploy **in the same
workflow run** — necessary because events created by `GITHUB_TOKEN` do not
trigger new workflow runs (so a separate `pages.yml` push trigger would
never fire for bot commits).

## 3. Pipeline stages

1. **Design (browser).** Sliders → recipe JSON (single source of truth:
   `blender/recipes.py` ≙ `docs/js/params.js` ≙ `schema/recipe.schema.json`).
2. **Dispatch.** Token → `workflow_dispatch` with `params_json`, or push of
   `requests/*.json`, or manual Actions run with typed inputs.
3. **Resolve recipe.** `tools/make_recipe.py` merges inputs and runs the
   same normaliser/clamper the generator uses (out-of-range values are
   clamped, enums validated, seed forced into uint31).
4. **Fetch Blender.** Official `download.blender.org` tarball for the pinned
   version (default 5.0.1), verified against the official `.sha256`,
   cached with `actions/cache` (key includes the version).
5. **Generate.** `blender --background --factory-startup --python
   blender/generate.py`. Generators build geometry → materials/textures →
   armature → weights → modifiers (Subdivision/Bevel stay live in the
   `.blend`; the exporter applies them) → procedural keyframes.
6. **Validate.** `tools/validate_glb.py` (stdlib-only): GLB magic/version/
   chunk lengths, non-empty bounded POSITION accessors, indexed TRIANGLES
   with materials, skins with joints + JOINTS_0/WEIGHTS_0, animation
   durations. `--strict` fails the build on any error.
7. **Archive.** `character.glb`, `character.blend`, `*.meta.json` (counts,
   bones, sha256), `*.recipe.json`, `validation.json` as a workflow artifact
   (30 days).
8. **Publish + deploy.** `tools/publish_model.py` copies GLB/meta/recipe to
   `docs/models/<slug>-<sha8>/`, upserts `docs/models/index.json`
   (idempotent by content hash), commits, and the `deploy-pages` job
   publishes `docs/` — now including your model in the gallery.

## 4. Quality system

Presets scale four coupled knobs (see README table):

- **Subdivision level** — the dominant cost. Level 2 quadruples level 1.
  Measured: character Medium at subdiv-2/radial-20 produced 172k tris;
  subdiv-1/radial-20 produces ~45k — so Medium is subdiv-1, High/Ultra are
  subdiv-2 with honest budgets (≤400k/≤700k).
- **Radial segments** — loft/limb ring resolution.
- **Texture size** — 512/1024/2048 px generated PBR maps.
- **Detail factor** — optional geometry: fingers, pupils/highlights,
  wheel spokes, hair strands, extra crystals, garment extras.

Two geometry lessons from render QA:

- **Support rings**: a 2-ring cone collapses to a point under Subdivision.
  Limbs are therefore 6-ring lofts with a bulge profile, and
  `tube_along_points` densifies sparse control points (≥3 rings/segment).
- **Shell clearance**: clothing shells must clear the *bulged* skin radius
  along their whole length (linear-taper shells vs bulged limbs), and must
  start/end collinearly past joints or as continuous tubes through joints
  (§2.5). The hip band garment covers trouser tops and the pelvis junction.

## 5. Measured budgets (reference machine: 4-core, Blender 5.0.1, `bpy` wheel)

| Build | Triangles | GLB size | Generate time |
|---|---|---|---|
| Character Low (casual, walk) | ~31k | ~2 MB | ~5 s |
| Character Medium (fantasy, wave) | ~45k | ~4.4 MB | ~11 s |
| Robot Low (idle) | ~6k | <1 MB | ~3 s |
| Creature Low (idle) | ~15k | ~1–2 MB | ~4 s |
| Car Low (idle) | ~4k | <1 MB | ~3 s |

On a free 2-core GitHub runner, add Blender download (cached after first
run) and expect roughly 2–5 minutes per build. Ultra characters are the
worst case (700k tris, tens of MB, several minutes) — by design you opt in.

## 6. Cost analysis (all $0)

- **GitHub Actions**: standard Linux runners are free for public repos.
  Cache keeps the ~380 MB Blender tarball warm (evicted after 7 idle days).
- **GitHub Pages**: published site ≤ 1 GB, soft bandwidth 100 GB/month —
  ample for recipes + a gallery of GLBs; keep Ultra models occasional.
- **Blender**: GPL, downloaded from `download.blender.org`, checksum-pinned
  per version in the workflow (verified against the official `.sha256`).
- **three.js**: MIT, loaded from CDN at runtime. No build step, no npm
  dependencies to maintain for the site itself.

## 7. Security model

- No secrets in the repo, ever. CI publishes with `GITHUB_TOKEN` scoped to
  the workflow’s `permissions:` block.
- The optional browser token is fine-grained, single-repo, and stored only
  in the user’s browser. Alternative manual path needs no token at all.
- Recipes are untrusted input: every numeric param is clamped to schema
  ranges and every enum whitelisted inside the generator before use.

## 8. QA process

- Unit tests (`tests/`): recipe normalisation/clamping, GLB validator
  (fixture + negative cases), publisher idempotency.
- CI (`ci.yml`): py_compile, unit tests, JS syntax, a recipe smoke-test for
  every generator, JSON validity of schema/examples/index.
- Visual QA during development: each generator rendered with Cycles at
  several frames/angles (`tools/render_preview.py`); bugs found this way
  (subdivision point-collapse, black normal maps, weight-regime artefacts,
  shell clearance) are documented in §2.4/§2.5/§4.

## 9. Roadmap

0. **Distribution = desktop application** — decided (§10.44): Windows GUI
   (Tauri) + Linux/Windows headless CLI via GitHub Releases; GitHub Pages
   hosting dropped. Regular releases bundle fresh gallery content;
   code signing and in-app update checks are later items. A Linux GUI
   shell is explicitly not planned (headless CLI covers Linux fully).
1. **MPFB2 backend (optional)** — done (§10.16–§10.36): CI-verified dressed
   humans with all clips, root motion, expressions, ARKit faceunits and
   viseme packs, published into the bundled gallery.
2. **Draco compression** — done (§10.7).
3. **Multi-preset build** — done offline (Low+Medium+High in one click); CI thumbnails also done (§10.5).
4. **Root-motion walk/run** variants — done (§10.6).
5. **Winged creature + Rogue outfit** — done (§10.8).
6. **In-CI thumbnails** — done: Cycles still from the `.blend` in `generate.yml` (§10.5).
7. **Headless agent mode** — done (§10.15): `tools/agent_generate.py` runs
   the whole pipeline from the CLI without a GPU (pip-`bpy` wheel or a
   `blender` binary), with a single-JSON stdout contract, exit codes,
   `--dry-run` recipe validation and seeded batch/random generation aimed
   at AI agents working in sandboxes.

## 10. Offline & local-first mode (added after review)

Requirement change: **the app must work without GitHub Actions**, and should
be able to use the user's own on-device resources. The Blender/Actions path
stays as the optional high-quality builder; everything below became the
default path.

### 10.1 Vendored engine + service worker (true offline)

three.js is no longer loaded from a CDN. The exact files used
(≤ 1 MB: `three.module.min.js`, OrbitControls, GLTFLoader, GLTFExporter,
OBJLoader, RoundedBoxGeometry, RoomEnvironment, BufferGeometryUtils) are
committed under `docs/vendor/three/` with a local import map — builds are
reproducible and immune to CDN outages. A service worker (`docs/sw.js`)
precaches the app shell + vendor files and then serves stale-while-revalidate
for all same-origin GETs, so after the first visit the site is a fully
offline PWA (manifest already present). Pitfall found in testing: one wrong
asset path (`loaders/` vs `exporters/` for GLTFExporter) makes
`cache.addAll` fail the whole install — all precache URLs are now fetch-verified.

### 10.2 On-device GLB build (no Actions, no account)

**Build offline** in the browser: the parametric model currently shown is
exported with three's `GLTFExporter` (binary GLB). Animations are *baked* by
sampling the same pose functions that drive the live preview at 30 fps over
one loop and recording every node's local position/quaternion(/scale) into
`VectorKeyframeTrack`/`QuaternionKeyframeTrack`s named `<node-uuid>.position`
— the exporter resolve nodes via `PropertyBinding.findNode`, which matches
uuids, so duplicate node names are harmless. The exported file was verified
with the repo's own strict validator (character walk: 13,364 tris, walk clip
2.4 s / 123 channels, valid). Trade-off vs. Blender: node-hierarchy animation
instead of a skinned mesh, no subdivision surface, flat PBR colours instead
of generated texture maps — declared honestly in the UI and README, and the
reason the Blender path remains as an option rather than being deleted.

### 10.3 User's own resources (import + local gallery)

- **Import**: `.glb`/`.gltf` via GLTFLoader, `.obj` via OBJLoader, recipe
  `.json` (sanitised through the same clamp/whitelist rules as drafts).
  Entry points: file picker **and drag & drop onto the viewport**.
  (`.gltf` files referencing external `.bin`/textures need their folder —
  blob URLs cannot resolve siblings; the error message says so.)
- **On-device gallery**: built/imported models are stored as Blobs in
  IndexedDB (`modelforge-local`), rendered in the “On this device” gallery
  with view/download/delete, and survive reloads/work offline. Object URLs
  are revoked after load; storage failures (private mode, quota) degrade to
  “download only” without breaking the build.
- Imported scenes re-export through the same GLB exporter (e.g. OBJ → GLB).

### 10.4 Systematic hardening bundled with this change

- Recipe/draft import is sanitised (`sanitizeParams`): unknown keys dropped,
  ranges clamped, colours/enums whitelisted — mirroring the Python side.
- WebGL-unavailable fallback stub: customiser, recipes and both build paths
  keep working on devices without WebGL (preview becomes a notice).
- Import-map/CDN removal also removes a tracking/availability dependency.
- “Reset design to defaults” button; viewport drag-over highlight;
  `preventDefault` on window drop so a missed drop never navigates away.
- Browser-tested end-to-end (headless Chromium): offline export magic bytes
  (`glTF`), strict-validator pass on the exported file, import via picker
  and drag-&-drop, IndexedDB persistence across reload, SW registration,
  generator smoke on mobile — 25/25 checks, zero console errors.

### 10.5 Multi-preset builds + gallery thumbnails

- **Multi-preset (offline):** one click loops Low/Medium/High through the
  same builder/exporter, restoring the user's selected preset afterwards;
  each result lands in the on-device gallery (and downloads, permission
  permitting). Measured on the test machine: ~0.6/0.7/0.9 MB for a character.
- **Local thumbnails:** at save time the preview renders one frame
  synchronously and downscales the canvas to a 320 px JPEG (~15–30 KB),
  stored next to the Blob in IndexedDB and shown on the card.
- **CI thumbnails:** the generate workflow renders `thumbnail.jpg` from the
  just-built `.blend` with `tools/render_preview.py` (Cycles CPU, 16 samples,
  480 px — seconds on the runner, no GPU needed; earlier assumption that CI
  must not render at all was too conservative for a single still).
  `publish_model.py` copies it into `docs/models/<id>/` and indexes it as
  `thumbnail`; older entries without one render text-only cards. JPEG output
  is selected by file extension in `render_preview.py`
  (`ImageFormatSettings.file_format` on Blender 4.x/5.x, `format` legacy).

### 10.6 Root motion for walk/run (Blender + offline)

Optional `root_motion` bool (character/robot/creature; Motion group in the
UI, first-class bool param through recipes.py/schema/params.js with
string-coercion on the Python side). Blender: the armature object travels
linearly along -Y (front) over the clip — walk `0.85·H` per gait cycle, run
`1.7·H`, creature `0.8/1.5·size` — keyframed at frame 1 (origin, so the
exported bind pose is unshifted) and the last frame; measured on the test
machine: character walk travels exactly -4.46 m over the clip and the GLB
gains one translation channel (57→58). Engines loop the clip back to the
origin; game code typically advances the character controller by the same
delta. The browser preview scales travel to 30% and centres it so the
subject stays framed (the baked offline export inherits the scaled travel —
documented approximation, true distance is a Blender-path feature).

### 10.7 Draco compression (optional Blender-build output)

Opt-in `draco` flag at recipe top level (normalized like `root_motion`),
UI checkbox persisted in the browser, workflow input `draco`, and
`--draco` flags on `generate.py`/`make_recipe.py`. `common.finish_and_export`
adds `export_draco_mesh_compression_enable` (level 7) and falls back to a
plain export with a log line on exporters without Draco. Measured: sample
character 4.77 MB → 3.26 MB (-32%), sword 292 KB → 269 KB (texture-bound);
strict validator passes (accessor min/max survive compression). The web
viewer vendors three's Draco decoder (`docs/vendor/three/libs/draco/gltf/`,
precached by the service worker) via `DRACOLoader.setDecoderPath`, verified
by loading a real Blender Draco GLB in headless Chromium, animation included.
Publish index records `draco: true/false` (badge in the gallery). Offline
browser exports are not Draco-compressed (GLTFExporter has no Draco support).

### 10.8 Creature wings + Rogue outfit

New creature param `wings` (`none`/`small`/`large`): one bone per side from
the shoulder blades (`wing.R`/`wing.L`, parented to `chest`) with a thin
double-sided membrane lofted between the arm bone, a rear strut point and a
trailing-edge midpoint, skinned to the wing bone and exported as
`doubleSided`. Wing bones flap in local X (mirrored per side): gentle idle
sway, small walk flap, stronger run flap, folded in sit. The browser preview
builds the same membrane and flapping. New character outfit `rogue`: leather
tunic + belt with gold buckle, open-front cape with flared hem, shoulder
mantle with gold clasp, deep hood, long sleeves, trousers and leather boots
— implemented in both the Blender builder and the three.js preview. Also
fixed two pre-existing issues found while testing: roomier long sleeves for
formal/fantasy/rogue (skin no longer pokes through) and a larger fantasy
tunic (removes a small skin artefact at the front hem).

### 10.9 Creature jump, Mage outfit, share links, gallery showcase

Creature `jump` clip: keyframed crouch → launch → airborne tuck → landing
with a parabolic root arc (~0.55·size peak; measured +1.0 m for size 1.7 in
Blender), mirrored in the browser preview; strong wing flap while airborne.
New character outfit `mage`: fitted robe top + straight robe skirt to
mid-shin, gold sash, collar trim, wide bell sleeves, pointed hat (brim,
bent crown, gold band) — Blender and preview. Share links: "Copy link to
this design" puts the full recipe in a `#recipe=<base64url>` URL hash; the
hash wins over the local draft on load (sanitized like any import), so a
design can be shared without an account or server. The published gallery
now showcases four models (Demo Hero, Shadow Rogue, Sky Stag with wings +
root motion, Archmage), each with a Cycles thumbnail.

### 10.10 MPFB2 photoreal path (experimental scaffold)

Probe results (2026-12-30): MPFB2 master (pinned commit `894957c`) is ~46 MB
as a codeload zip and ships its own base mesh + targets; the makehuman
system-assets pack (skins/hair/clothes .mhclo) is a separate download.
MPFB2 >= 0.9 is a Blender *extension* — the pip `bpy` module used locally
cannot install it (`package_install_files` ops absent; legacy addon enable
fails with "package does not name an extension"), so verification must
happen with a real Blender binary in CI. Deliverables: `tools/setup_mpfb.sh`
(downloads the pinned MPFB2, builds/installs the extension, probes the
Python API), `tools/mpfb_build_human.py` (recipe → MPFB human: macro
targets for height/weight/muscle/age, GAMEENGINE skin, `game_engine` rig,
optional hair/clothes assets, exact-height scaling, .blend + .glb export)
and `.github/workflows/photoreal.yml` (manual dispatch only, artifact
upload; deliberately separate from the default pipeline). Open follow-ups:
first CI run to shake out extension-install differences between Blender
versions, system-assets pack wiring, and retargeting ModelForge clips onto
the GameEngine rig (MPFB2 ships bone-mapping CSVs under
`src/build_utilities/translate_game_engine_to_rigify.csv`).

### 10.11 Shield generator, sword blade styles, complete gallery

New `shield` generator (the 8th): polar-grid plate mesh from a shape
outline (round/kite/heater/tower sampled by ray-polygon intersection),
curved front with flat back and side wall, proud rim band, dome/spike boss,
painted emblem (cross/stripe/disc) and a back grip — object-level
spin/float/idle animation like the other props, in Blender and in the
three.js preview. Sword gains `blade_style`: `straight` (curve ignored),
`curved` (curve baked to at least 0.55) and `dagger` (short, wide,
straight). The published gallery now covers all 8 generators with 10
models (Demo Hero, Shadow Rogue, Sky Stag, Archmage, Scout Robot, GT
Coupe, Knight's Blade, Cherry Tree, Amethyst Cluster, Crusader Shield),
each generated locally, strict-validated and thumbnailed with Cycles.
Service-worker cache bumped to `modelforge-v3` for the updated JS.

### 10.12 Creature tail styles + character beard

Creature `tail_style`: `none` (hidden stub), `short` (45% length), `long`
(default, unchanged), `club` (tube swells to a ball tip) and `spade` (flat
wide blade tip) — drives bones, tube radii and tip mesh in Blender,
mirrored in the preview. Character `beard`: `none`/`short`/`full` tapered
loft hanging from the jaw in hair colour (mouth stays clear), previewed as
a tapered cylinder; character-only by construction (robot uses its own
builder). Verified with Blender renders (club/spade/full beard),
strict-valid GLBs, and browser checks for param presence/absence per
generator.

### 10.13 CI hardening + robot backpacks + creature mane

CI (`ci.yml`) now also: (a) smoke-normalizes *every* example recipe and
includes `shield` in the generator list (it was missing); (b) runs a
schema↔recipes sync unit test (`tests/test_schema_sync.py`) so
`schema/recipe.schema.json` can never silently drift from
`blender/recipes.py` ranges/enums or the generator enum; and (c) has a
`build-smoke` job that downloads the checksum-verified portable Blender
(same pattern/cache as `generate.yml`), builds all 8 generators at the low
preset and strict-validates each GLB — the job's commands were simulated
locally with pip-`bpy` (8/8 OK in ~15 s). Content additions: robot
`backpack` (none/box/twin oxygen tanks with accent caps) and creature
`mane` (none/short/long flattened ridge segments along the neck/back in
darkened fur), both mirrored in the preview.


### 10.14 Systematic param audit, glasses, car tuning, web-sync guard

A full param-by-param audit (every `recipes.py` param checked against the
Blender builders, `docs/js/preview.js`, `docs/js/params.js` and the schema)
found exactly one real gap: `character.jaw_width` was never mirrored in the
preview — fixed by applying the same smoothstep taper to the preview skull
geometry. New content: character `glasses` (none/round/square/shades —
torus frames + bridge + temples skinned to the head; shades get filled
dark lenses) and car `bullbar`/`roof_box` booleans (chrome tube guard;
dark cargo box with paint-matched lid), both mirrored in the preview.
`tools/check_web_sync.mjs` + `TestWebSync` now lock `params.js` to
`recipes.py` (kinds, ranges, enum values, defaults and clip lists), so
web/recipe drift fails CI like schema drift does. QA on the new gallery
builds fixed three long-standing garment issues: beard rings now curve
back to hug the neck (a straight vertical panel before), the hip band is
larger/lower (pelvis skin showed at the waist), and formal/fantasy long
sleeves got wider elbow radii plus intermediate rings (skin poked through
at a bent elbow). `generate.py` now writes the recipe-name slug into the
meta (was the output file name), so `publish_model.py` derives proper
`slug-sha8` ids by default. Gallery grew to 12 models
(`the-professor-27b0c3aa`, `overlander-suv-79d7d08e`). Verified with
strict-valid Blender builds + renders (glasses front/close-up, shades,
bull bar/roof box), browser tests (7/7 new, 25/25 + 4/4 regressions) and
33 Python unit tests.


### 10.15 Headless agent mode (no GPU, no browser, no Actions)

Requirement: AI agents in GPU-less sandboxes must be able to drive the
whole pipeline from a terminal. `tools/agent_generate.py` is the single
entry point: recipe (flags, `--set`, `--params-json` or an existing
`--recipe` file) → headless Blender build → strict GLB validation →
optional Cycles thumbnail → optional gallery publish
(`tools/publish_model.py`). Everything is CPU-only: generation is pure
`bpy` geometry work (measured budgets in §5), thumbnails render Cycles at
24 samples / 480 px.

Blender is driven headlessly in whichever form exists: the `bpy` wheel
importable by the current interpreter (generation is a subprocess of
`blender/generate.py`, whose direct-script mode the wheel supports), or a
`blender` binary on PATH (`--python` mode). Detection uses
`importlib.util.find_spec` so the parent process never imports `bpy`.

Agent contract:

- Diagnostics go to **stderr**; **stdout carries exactly one JSON object**
  (`status`, `environment`, `results[]` with per-item seed/files/validation/
  triangles/duration).
- Exit codes: `0` ok or dry run, `1` generation/validation failure,
  `2` environment missing (with an install hint in the JSON).
- `--dry-run` builds and writes the normalized recipe JSON without
  Blender, so an agent in a plain-Python sandbox can validate a design
  before spending build time; `--count N` + `--random-params` generates N
  seeded variants (params drawn from the `recipes.py` spec ranges) in one
  call — e.g. gallery sweeps.
- The tool also works when launched as `blender --python
  tools/agent_generate.py -- <args>` (everything after `--` is parsed).

Verified end-to-end in a GPU-less sandbox with the pip `bpy` wheel: a
2-item randomized creature batch with thumbnails finished in ~17 s
(both strict-valid), and a publish run produced a correct
`slug-sha8` gallery entry in a scratch repo. Unit tests
(`tests/test_agent_generate.py`) cover the no-Blender paths (coercion,
recipe building, dry-run JSON contract, exit-2 environment handling) so
plain-Python CI exercises them; the CI checks job also smoke-runs
`--dry-run`. The MPFB2 photoreal path (§10.10) is expected to ride on
this CLI once its CI run works, and the bpy-free pieces (recipes,
validation, publishing) already run anywhere Python 3.10+ does.

## 11. References

- Blender glTF exporter documentation (apply modifiers, animation modes).
- MakeHuman Community — MPFB 2 documentation & licensing (GPL code, CC0 core
  assets): <https://static.makehumancommunity.org/mpfb/>
- glTF 2.0 specification (Khronos).
- GitHub docs: Pages limits; Actions `GITHUB_TOKEN` event behaviour;
  fine-grained PAT repository permissions.

### 10.16 MPFB2 first run green (2026-12-31)

The experimental photoreal pipeline now runs end-to-end in CI (run
`53042626967`, all steps green: install → build → strict-validate →
upload). Getting there took a chain of fixes, each verified locally
with pip-`bpy` 5.0.1 before hitting CI again:

- **Blender 5.0 extensions API:** install via
  `bpy.ops.extensions.package_install_files(filepath=…, repo="user_default",
  enable_on_install=True, overwrite=True)` (plural namespace; writes the
  user prefs so later `--python` runs see the add-on). In a *fresh* process
  the extension is not auto-imported under pip-`bpy`, so the builder calls
  `bpy.ops.preferences.addon_enable(module="bl_ext.user_default.mpfb")`
  before importing the services.
- **Setup script** (`tools/setup_mpfb.sh`): builds the extension zip
  deterministically from the pinned MPFB2 archive (manifest at zip root),
  absolutizes `BLENDER_BIN` before `cd`, installs with the operator +
  `save_userpref()`, probes in a fresh process *without* `--factory-startup`,
  and emits `::error::` log tails on failure.
- **Export hygiene** (`tools/mpfb_build_human.py`): MPFB's
  `create_character_copy` leaves both the working character and the export
  copy (plus two rigs) in the scene, and the factory `Cube`/`Camera`/`Light`
  would export too. The builder now deletes everything outside the export
  hierarchy, then saves/exports exactly one skinned character (53 joints,
  ~26.8k tris at the default base mesh). The meta tail reads the surviving
  export armature only (the working-rig reference would be dangling).
- **Validator fix** (`tools/validate_glb.py`): the skin check previously
  required `JOINTS_0`/`WEIGHTS_0` on *every* primitive in the file, which
  false-positives on static meshes. It now checks only the meshes that a
  node actually skins with that skin (regression tests in
  `tests/test_validate_glb.py`).

Known gaps (unchanged): hair/clothes/eyes are skipped because the
MakeHuman *system-assets* pack is not wired (`LocationService` has no
env-var override; the skin material falls back to a procedural Principled
material), there are no animation clips yet (rest pose only), and the
characters/figures are nude by default — the photoreal workflow is a
technology preview, not a product path. Next photoreal steps: wire the
system-assets pack (hair/eyes/clothes), add idle/walk pose baking, and
publish the result into the gallery with a thumbnail.

### 10.17 Agent introspection flags (2026-12-31)

`tools/agent_generate.py` gained two pure-data modes that need **no Blender
environment** (they run anywhere plain Python runs, exit 0):

- `--list-generators` → JSON overview: every generator with its param count
  and animation clips, plus the preset list.
- `--describe <generator>` → the full machine-readable parameter spec
  (name, type, min/max or enum values, default) plus presets and clips.
  Unknown generators return `{"status": "invalid_arguments", ...}` with exit 1.

This lets headless AI agents discover the schema before generating, instead
of scraping `blender/recipes.py` or the website JS. Covered by
`tests/test_agent_generate.py` (`TestIntrospection`).

### 10.18 MPFB system assets wired (2026-12-31)

The photoreal pipeline now dresses the human from the official MakeHuman
system-assets pack (CC0, ~267 MB):
`https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip`
(mirror: `files1.makehumancommunity.org`). `tools/setup_mpfb.sh` downloads
it (cached in CI under `.build/system-assets`), installs it with MPFB's own
`AssetService.install_asset_pack_zip(..., "INSTALL")` into the MPFB user-data
directory, and probes for `low-poly` eyes, `short01` hair, a casual suit and
a skin `.mhmat` — failures are loud (`::error::` + log tail).

`tools/mpfb_build_human.py` mappings were re-verified against the pack's
published asset list:

- **Eyes** `low-poly`/`high-poly`, **eyebrows** `eyebrow001`, **eyelashes**
  `eyelashes01` now attach in addition to hair/clothes.
- **Hair:** short/long/ponytail/bob/braid/afro exist in the pack;
  `bun`→ponytail, `mohawk`→short03, `curly`→afro approximate (no such
  assets in the CC0 pack).
- **Outfits:** the pack ships gendered suits (`male_/female_casualsuit*`,
  `*_elegantsuit01`, `female_sportsuit01`, `male_worksuit01`) and shoes
  only — no robe/dress/armor. `formal/fantasy/armor/dress/rogue/mage` fall
  back to the elegant suit; female variants are tried first (our human
  blends the gender macro at 0.5 over a female-based basemesh, which can
  cause minor clipping with gendered cuts).
- **Skin:** the recipe skin tone is bucketed by luminance to the closest
  `young_<african|asian|caucasian>_<female|male>.mhmat`; the procedural
  Principled fallback remains if no pack skin is found.

Two robustness fixes came out of the local dress rehearsal (pip-`bpy` +
a locally staged copy of the same asset names): the exact-height scale is
now **baked into the basemesh vertices before rigging/fitting** (object
scale left rig and clothes behind — hair sat ~20 cm too low), and a
**material guard** fills empty material slots on exported meshes (MPFB's
export copy can drop the eye material, which strict validation rejects).

Verified locally first (dressed build attaches skin/eyes/brows/lashes/
hair/suit, one skin with 6 meshes, strict-valid; installer headless OK),
then end-to-end in CI with the real 267 MB zip (photoreal run
`53045060006`, all steps green; the applied-asset log lines are surfaced
as workflow annotations: skin `young_caucasian_female`, eyes `low-poly`,
brows/lashes, hair `short01`, clothes `female_casualsuit01`).

### 10.19 MPFB idle clip baked (2026-12-31)

The photoreal human now ships with a baked **idle** animation instead of a
pure rest pose. `tools/mpfb_build_human.py` keys a subtle 2 s looping idle
(30 fps, frames 1–61) onto the surviving export armature after cleanup:
breathing pitch on spine/clavicles, gentle head/neck yaw-pitch drift and a
slight arm sway, all ≤ ~2° and 2 s-periodic for a clean loop. Rotations are
composed as small armature-space axis deltas onto each bone's rest
orientation (`R_local = R_rest⁻¹ · Δ · R_rest`), so the result does not
depend on guessing the rig's bone-local axes. Bone names are those of
MPFB's `game_engine` rig; unknown/missing bones are skipped.

The clip is selected by the recipe (`animation.clip`, default `idle`;
`animation.fps` honored). Other clips (`walk`, `run`, …) are not baked
yet — gait synthesis for the MH rig is a separate roadmap item; requesting
one logs a warning and exports the rest pose. Verified locally: strict
validation reports `animations: [{name: idle, duration: ~2.03 s}]` with no
warnings; the baked action is also present in the saved `.blend`.

### 10.20 Photoreal gallery publishing (2026-12-31)

The photoreal workflow gained an opt-in `publish_to_gallery` input. When
set, it copies `recipe.json` next to the build outputs, runs
`tools/publish_model.py` (the same publisher as `generate.yml`), and pushes
a `chore(models): publish photoreal human <id>` commit to the dispatched
branch (`contents: write` is now declared for this manual-only workflow).
To make gallery entries complete, the MPFB meta now carries a `slug` and an
`output` block (`triangles`, `bones`, `animations`, `draco`) mirroring the
Blender pipeline, so the published entry shows the same fields as
procedural models. Verified locally against a scratch gallery root.

### 10.21 Photoreal texture cap (2026-12-31)

The first published photoreal GLB was 22.5 MB, of which 16.3 MB were the
pack's embedded 2048px PNG textures — too heavy for the mobile-first
gallery. The MPFB builder now downscales Blender images above
`texture_max` (recipe param, default 1024 px, 0 disables) before
saving/exporting, keeping the dressed human but trimming the payload.

### 10.22 MPFB walk cycle baked (2026-12-31)

The procedural clip baker now also produces a **walk** cycle: a 1 s
in-place (treadmill) gait at 30 fps, two steps per loop. Legs swing from
absolute forward/back angles (thigh ±0.55 rad); knees flex with a shaped
swing-through curve (peak bend mid-swing, near-straight at contact);
feet stay near-flat with toe-off; arms counter-swing against the
same-side leg with a slight elbow bend; pelvis yaws/rolls a few degrees
with a small vertical bob; spine keeps a slight forward lean while the
head counter-stabilizes. Segment angles are keyed parent-relative
(calf vs thigh, forearm vs upper arm), composed as armature-space deltas
onto rest orientations like the idle (§10.19). Verified locally with
side-view frame renders (heel strike / toe-off read correctly) and
strict validation (`walk`, ~1.03 s).

Known limits: in-place only (no root travel); the elegant suit's skirt
clips at stride extremes — use pants outfits (casual) for walking;
run/jump clips are not baked yet.

### 10.23 MPFB run cycle baked (2026-12-31)

Added a **run** clip to the procedural baker: 0.7 s cycle (two steps +
flight phases) at 30 fps. Compared to walk (§10.22): thigh swing ±0.85 rad,
knee flexion peaks ~1.5 rad in swing-through (heel kick) and is lower at
contact, stronger toe-off flick, arm counter-swing ±0.65 rad with bent
"runner's L" elbows (~1.05 rad), pelvis yaw/roll plus a twice-per-cycle
vertical bob (flight), ~0.22 rad forward torso lean with head
counter-stabilization. Verified locally with side-view renders at four
cycle phases (stride, toe-off and flight read correctly) and strict
validation (~0.73 s). Jump remains unimplemented.

### 10.24 MPFB jump cycle + spine-lean sign correction (2026-12-31)

Added a **jump** clip: 0.9 s in-place vertical jump built from smooth
phase bumps — stand → crouch (hips/knees flex, torso folds forward,
arms swing back) → launch (extension + plantarflexion, arms drive
overhead) → airborne tuck → land/absorb → stand. The pelvis rides a
vertical bone-offset curve (−0.30 m crouch … +0.30 m apex) so feet plant
at crouch/land and clear the ground in flight. Verified locally with
side-view renders (crouch and apex read correctly) and in CI (published
`photoreal-jumper-*`, strict-valid locally). Note: the workflow's
applied-assets annotations cap out around ten lines, so long builds may
not surface the "baked clip" line there — the GLB/meta are ground truth.

Reviewing those renders also caught a latent bug in walk/run: for the
up-pointing spine bones, forward lean is a *positive* pitch around the
armature X axis, but the specs applied the leg convention (negative).
Walk's error was negligible (0.05 rad), run's lean was backwards
(−0.22 rad). All spine/neck/head pitches in walk/run/jump are now
signed consistently (lean +, gaze counter −), verified by re-renders.
The runner gallery entry was re-published with the fix.

### 10.25 MPFB wave + sit clips (2026-12-31)

Completed the character clip set with **wave** (2 s: right arm raises
sideways via roll, forearm continues up, hand oscillates at 3× base
frequency, head tilts toward the raised hand) and **sit** (2 s:
invisible-chair pose — pelvis dropped 0.45 m, thighs horizontal, calves
vertical with feet planted, forearms resting toward the knees, subtle
breathing/head drift). The MPFB baker now supports
idle/walk/run/jump/wave/sit — the full clip list of the procedural
character generator except dance/talk (flavor clips). Verified locally
with three-quarter (wave) and side (sit) renders.

### 10.26 Service-worker update banner (2026-12-31)

The offline shell (`docs/sw.js`, now cache `modelforge-v7`) no longer
calls `skipWaiting()` on install, so a newer version waits instead of
activating silently. `initServiceWorker()` in `docs/js/app.js` (now the
single registration site) shows a small pill banner ("A new version of
ModelForge is ready" → **Update now** / dismiss) when a worker is
waiting; accepting posts `SKIP_WAITING`, and a guarded `controllerchange`
handler reloads the page exactly once (first installs, which have no
previous controller, never reload). Verified headlessly (puppeteer,
simulated v7→v7upd update served by rewriting `sw.js` mid-test): banner
appears on waiting update, accepting activates the new cache and reloads,
banner stays hidden otherwise, zero console errors (8/8 checks).

### 10.27 Agent batch profiles (2026-12-31)

`tools/agent_generate.py` gained named **profiles** — curated default sets
(generator/preset/animation/params/count/random/draco/thumbnail/publish)
for repeatable headless batches: `knight`, `archmage`, `overlander`,
`forest-spirit`, `creature-batch` (6 seeded random creatures), `game-ready`
(low + Draco) and `smoke` (fast sword). `--list-profiles` prints them as
JSON (no Blender needed); `--profile NAME` applies one. Precedence:
explicit CLI flags > `--recipe` file > profile > built-in defaults
(params merge in that order; randomization, when active, replaces params
before `--set` applies). Unknown profiles return
`{"status": "invalid_arguments", "profiles": [...]}` with exit 1. Profile
params are validated against `recipes.PARAM_SPECS` in
`tests/test_agent_generate.py` (every profile param must survive
normalization), and CI smoke-tests `--profile knight --dry-run`.

### 10.28 MPFB root-motion walk/run (2026-12-31)

Walk/run can now bake **root motion**: with `"root_motion": true` in the
recipe (top-level or in params), `_bake_clip` keys the Root bone's
location along the armature forward axis (−Y) at gait speed (walk
1.4 m/s, run 3.2 m/s) over the clip. The forward direction is converted
into the Root bone's local frame via its rest rotation, so no axis
guessing is involved. Verified locally: pelvis travel frames 1→30 =
Δy −1.37 m (expected −1.36), Δx/Δz ≈ 0, GLB strict-valid with the walk
clip. Default remains in-place (better for looping gallery previews);
the meta `output.root_motion` flag records the mode. Clips loop with a
teleport back to origin, as with the procedural pipeline's travel mode.

### 10.29 MPFB dance + talk clips — clip set complete (2026-12-31)

**Dance** (2 s): beat bounce (pelvis bob 2×/cycle + slight drop), hip
sway/yaw, alternating arm pumps with bent elbows, a right-arm overhead
accent on the second beat, knee bounce, head bob. **Talk** (2 s): head
nods with slow yaw drift, breathing, and a right-hand gesture pulsing in
sync with the nods; the game_engine rig has no jaw bone, so speech is
sold by head/hand motion. One subtlety found while verifying talk: the
rig's rest pose is an A-pose (~40° arm abduction), so the gesturing arm
needs negative roll (adduction) to read as a waist-level gesture.

The MPFB baker now supports the full procedural character clip list —
idle, walk, run, jump, wave, sit, dance, talk — all strict-validated.
Verified locally with three-quarter renders (dance accent, talk gesture).

### 10.30 Gender-aware outfit order + shoes (2026-12-31)

Outfit candidate ordering is now gender-aware: recipes with a beard try
the pack's male cuts first, others try female cuts first (the basemesh
blends gender=0.5 over a female base). Suffix groups
(`casualsuit01`, `elegantsuit01`, …) are expanded per gender prefix, so
fallback chains stay short. Additionally, the pants outfits
(casual/sport/work/scifi) now add pack shoes (`shoes01`) when the suit
attached — pack suits end at the ankles and previously rendered bare
feet. Verified locally: bearded recipe picks `male_casualsuit01` +
`shoes01` (7 meshes, strict-valid, shoes fit).

### 10.31 MPFB facial expressions as morph targets (2026-12-31)

The recipe param `expression` (`neutral` default, or `smile`, `sad`,
`angry`, `surprised`) loads classic MPFB expression-unit targets
(`targets/expression/units/<ethnicity>/*.target.gz`, bundled with the
extension — no extra pack download needed) via
`TargetService.load_target` at preset weights, before the height bake,
so `Mesh.transform()` scales the key coordinates together with the
Basis. The ethnicity folder follows the same skin-luminance bucket as
the skin material (african/asian/caucasian). Like the macro details,
the units ride along as glTF morph targets with the preset weights as
mesh weights (`targetNames` carry the unit stems): the expression
applies by default in viewers and game engines can re-pose it.
Presets: smile = mouth-corner-puller 1.0 + mouth-upward-retraction 0.5
+ eye slits 0.3; sad = mouth-depression 0.85 + inner-brow-up 0.7 +
mouth-compression 0.3; angry = brow-down 1.0 + nose-compression 0.55 +
mouth-compression 0.6 + eye slits 0.35; surprised = brow-up 0.75 +
mouth-open 0.55 + eyes-opened-up 0.6. The meta JSON records
`expression` (also mirrored in `output`), and `photoreal.yml` gained an
`expression` choice input that injects the param into either recipe
path. Verified locally: all four expressions build strict-valid
(30,778 tris / 53 bones, morph names + weights exact) and read clearly
in clay face renders against the neutral baseline. Known limits: brow
and eye units deform the basemesh only — the fitted eyebrow/eye meshes
do not follow (no morph interpolation to children yet). The ARKit
faceunits01 pack (52 channels, separate download) remains a possible
future upgrade.

### 10.32 Photoreal gallery completed (2026-12-31)

Published the remaining MPFB clips and the first expression model to
the website gallery via `photoreal.yml` (`publish_to_gallery=true`,
runs 53124421090–53124853071): `photoreal-waver-b61c7e37` (wave),
`photoreal-sitter-26f6cd95` (sit), `photoreal-dancer-90473ca4`
(dance), `photoreal-talking-human-44ff4c75` (talk) and
`photoreal-smiling-human-6c1f7f0a` (idle + smile expression, casual
outfit incl. pack shoes from §10.30). All five are strict-validated in
CI before publishing and re-validated locally from the committed
files; the smiling model's GLB carries the 4 smile morph targets at
the exact preset weights. The gallery now lists all eight photoreal
clips (idle/walk/run/jump/wave/sit/dance/talk) and grows from 17 to
22 models. `tools/publish_model.py` now also indexes the meta
`expression` field (covered by a test); the smiling entry was patched
in place. The older neutral `photoreal-human-22374d49` idle entry
(predates shoes/gender-order) stays as-is.

### 10.33 Refreshed neutral idle in gallery (2026-12-31)

Republished the neutral idle with the current builder (run
53149584081) as `photoreal-human-dfe5025c` — casual suit incl. pack
shoes (§10.30) — and removed the superseded `photoreal-human-22374d49`
entry (directory + index row). Gallery count unchanged by the swap.

### 10.34 ARKit faceunits01 morphs (2026-12-31)

The recipe param `arkit_faceunits` (workflow input `faceunits` in
`photoreal.yml`) loads the 52 ARKit face-unit channels from the
official faceunits01 functional pack
(`https://files.makehumancommunity.org/functional/faceunits01.zip`,
mirror on files1; SHA-256 `d113107b…ce7146`, CC0). `setup_mpfb.sh`
downloads (cached in `.build/faceunits01`), checksum-verifies and
installs it via MPFB's pack installer; every failure only warns and
the builder falls back to the classic units from §10.31. When the pack
is present, the ARKit channels replace the classic units entirely:
loaded pre-height-bake in the same key space as the macro details,
preset weights set on the bare ARKit morph names (smile/sad/angry/
surprised map to mouthSmile/browDown/jawOpen/…), and interpolated onto
the fitted children. Two traps found while integrating: (1)
`Mesh.transform()` scales verts but NOT shape-key data, so targets
must load before the height bake (post-bake loads land in the wrong
space — deltas off by the full height factor); `FaceService` target
deltas also carry MPFB's 0.1 `scale_factor` (pack files are authored
in 10×-meter units). (2) `FaceService.interpolate_targets()` offsets
from mesh verts, which mixes scaled verts with unscaled key data
after our height bake (measured 23 cm garbage offsets), so the
builder interpolates manually in key space:
`(key − BasisKey) × height_scale` applied to child verts via the
MHCLO vertex maps. Verified: CI runs 53150769152 (52 channels, 97
child keys interpolated) and 53150894787 publishing
`photoreal-arkit-human-641e31cb` (14 MB GLB, strict-valid; real-pack
smile renders naturally with brow/eye meshes following their units).
Gallery now has 23 models.

### 10.35 Viseme mouth animation (2026-12-31)

Recipe param `visemes` (workflow input `visemes` in `photoreal.yml`)
loads phoneme viseme morphs from the official functional packs:
visemes01 (Microsoft-style, 22 channels) and/or visemes02
(Meta/Oculus-style, 15 channels), from
`https://files.makehumancommunity.org/functional/visemes01.zip` /
`visemes02.zip` (files1 mirrors, CC0; the pack pages publish no
checksum, so — unlike faceunits01 — none is pinned).
`setup_mpfb.sh` downloads them (`.build/visemes01|02`, CI-cached),
installs via MPFB's pack installer and probes a known target
(`aa_ah_ax_01` / `aa`); failures only warn. Channels load
pre-height-bake and interpolate onto fitted children exactly like
the ARKit units (§10.34 space rules).

The talk clip now animates the mouth: `_morph_values` evaluates a
10-segment pseudo-speech script over the 2 s clip (raised-cosine
`sin(πu)^1.5` bumps, silence at both ends so the loop closes),
resolving each phoneme Microsoft → Meta → ARKit
(`jawOpen`/`mouthClose`/`mouthFunnel`) names. The wave clip instead
ramps the static expression preset through a smoothstep envelope
(up 0.3–0.9 s, hold, down 1.4–1.9 s), so expressions animate in/out
rather than starting frozen. Keyframes are written on the export
basemesh per frame; Blender's glTF exporter emits shape-key
animation as a separate animation (named after the mesh data), so
the builder merges every animation into the single named clip after
export (JSON channel remap, binary untouched — 160 channels:
159 TRS + 1 weights).

Verified: local builds with synthetic fixtures (animation probe:
viseme bumps land on their segment peaks, wave envelope peaks at
the full preset mid-clip); CI run 53154274344 with the real
visemes01 pack (22 channels loaded) publishing
`talking-human-visemes-5ffbe507` (13 MB GLB, strict-valid; Blender
probe: all 22 viseme deltas 3–21 mm over 1,300–2,200 verts,
`sil_00` neutral by design, animated values peak per segment —
`aa_ah_ax_01` 0.86 at 0.25 s, `ey_eh_uh_04` 0.97 at 0.50 s — and
return to neutral at both loop ends); CI run 53154276946 separately
verifies the wave+smile envelope path on classic units. Gallery
now has 24 models.

### 10.36 Viseme variants + index visemes field (2026-12-31)

`publish_model.py` now records the builder's viseme channel count
in the gallery index (`visemes`, mirroring `expression`); the
existing `talking-human-visemes-5ffbe507` entry was backfilled
with 22. `origin/main` (one bot publish,
`untitled-model-6638e927`) was merged into the PR branch:
`index.json` unioned by `id` (25 entries), dropping
`photoreal-human-22374d49`, which §10.33 had intentionally
replaced — the naive union resurrected its dangling entry.
PR #3 is mergeable again. The remaining §10.35 variants were
published and probe-verified with the real packs:
Meta-viseme talk `talking-human-meta-visemes-9cabec44`
(CI 53154946481; 15 `viseme_*` channels, deltas 3–18 mm,
segment phonemes resolve to Meta names, `viseme_sil` neutral;
index `visemes: 15`); wave+smile
`waving-human-smile-a6b708c8` (CI 53155065767; envelope peaks
at the full preset 1.0/0.5/0.3 mid-clip with static weights 0 —
the expression is animated, not frozen); ARKit+Microsoft talk
`talking-human-arkit-visemes-db38353c` (CI 53155180007;
94 morph keys, static ARKit smile 0.9/0.3/0.2 held while the
22 Microsoft visemes animate on top). Gallery now has 28 models.

### 10.37 ARKit expression presets completed (2026-12-31)

The remaining ARKit presets (only smile had been real-pack
verified, §10.34) were published as idle models via the
`expression` + `faceunits` workflow inputs, each strict-valid
and probe-verified against its preset map:
sad `photoreal-arkit-sad-7cba4378` (CI 53155710937;
mouthFrown 0.8 at 6.7 mm/864 verts, browInnerUp 0.65,
mouthShrugLower 0.3), angry
`photoreal-arkit-angry-ad2e0f7a` (CI 53155841927;
browDown 1.0 at 7.0 mm, noseSneer 0.4, mouthPress 0.5,
eyeSquint 0.4), surprised
`photoreal-arkit-surprised-33cfeae3` (CI 53156002575;
browOuterUp 0.7, browInnerUp 0.4, eyeWide 0.7, jawOpen 0.45
at 38.7 mm, mouthFunnel 0.3). All preset weights match the
map exactly and non-preset units sit at 0, so the full
classic+ARKit expression matrix (4 presets × 2 channels) is
now real-pack verified. Hygiene pass before publishing:
gallery integrity audit clean (files present, SHA-256/sizes
match for all 28 entries) and PR #3 confirmed mergeable
against an unmoved `main`. Gallery now has 31 models.

### 10.38 PR #3 merged + multi-preset builds (2026-12-31)

PR #3 merged cleanly (`--merge`, merge commit `acde22d`; no
conflict resolution needed thanks to the §10.36 index union).
`generate.yml` gained an optional `presets` input
(comma-separated subset of low,medium,high,ultra): one dispatch
now builds, strict-validates, thumbnails and publishes a variant
per preset — variant recipes derive from the resolved base
recipe with the preset swapped and, in multi mode, the display
name suffixed (`Demo Hero (High)`); all variants land in a
single bot commit. The single-preset flow is unchanged
(`out/` dir, `model_id` output; the job additionally outputs
`model_ids`), job timeout raised to 40 min. Verified locally
end-to-end (low 32.6k tris / high 283k tris, distinct publish
ids) and in CI run 53204306084: generate job green, publishing
`demo-hero-low-b15f786a`, `demo-hero-medium-25ad09c7` and
`demo-hero-high-c84841b5` in one commit. The run's only failure
is the known `deploy-pages` job, which fails until GitHub Pages
is enabled in the repo settings. Merging `main` back for PR #4
(required an index union again — `main` had gained
`untitled-model-19ee0f76` meanwhile) leaves PR #4 mergeable.
Gallery now has 35 models.

### 10.39 Desktop app (Tauri/Windows) + standalone headless CLI (2026-12-31)

**Desktop (Windows-only):** `desktop/` is a Tauri 2 shell around the
existing web app — `scripts/prepare.mjs` stages `docs/` verbatim into
`desktop/www` (gitignored; ~271 MB including gallery models, so the
app is fully offline like the PWA), `tauri.conf.json` bundles an NSIS
installer (`app.modelforge.desktop`), icons are PIL-generated
placeholders, capabilities grant core + opener, and `lib.rs` exposes
an `app_info` IPC command. `.github/workflows/desktop.yml` builds it
on `windows-latest`.

**Headless standalone (Linux + Windows):** `tools/modelforge_cli.py`
(stdlib-only) wraps `agent_generate.py` with Blender discovery
($BLENDER_BIN → PATH → per-user cache → well-known locations) plus
`--install-blender`/`--auto-install`/`--blender-path` for
checksum-verified portable-Blender downloads (same official URLs and
SHA-256 flow as CI). `agent_generate.detect_environment` now honors
`BLENDER_BIN` too. Frozen via `packaging/modelforge.spec` (PyInstaller
onefile; bundles `blender/` + the tools payload in checkout layout
under `_MEIPASS`). `.github/workflows/headless.yml` builds Linux +
Windows binaries and smoke-tests help/list, the real download,
`--blender-path`, and a Linux generation end to end.

Verified in this environment: launcher unit tests (11, incl. offline
install happy path + checksum mismatch), a `_MEIPASS`-layout
simulation of the frozen binary (`--list-generators`, `--dry-run`,
`--doctor` from the staged tree), the staging run, and JSON/TOML/YAML
validation of all configs. Deliberately pending: the first real
Tauri Windows build and PyInstaller binaries from GitHub Actions
after this PR merges — GitHub registers `workflow_dispatch`
workflows only once they exist on the default branch (both
dispatches from the feature branch returned 404, as expected), and
the sandbox Python is statically linked (no `libpython`), which
blocks a local PyInstaller build but not the CI runners'. Linux
desktop bundling is out of scope by decision; Linux gets the
headless binary.

### 10.40 Desktop + headless CI builds verified (2026-12-31)

First real builds of both new workflows (enabled once PR #4 put
them on `main` — GitHub registers `workflow_dispatch` workflows
only from the default branch): the headless matrix (run
53207661361) and the desktop Windows build (run 53208509270) are
both green end to end, with artifacts uploaded.

Headless took two diagnosed fixes (found via the smoke step's
::error:: annotations + always-uploaded smoke artifacts, since
job logs are not reliably retrievable through the API):
(1) the smoke step's `| head -3` pipe died under `pipefail`
(BrokenPipe) — removed, and the launcher entrypoint is now
BrokenPipe-safe; (2) the real root cause: the frozen binary died
with `ModuleNotFoundError: json` in `agent_generate.py`, because
runtime-loaded data files (agent_generate/validate_glb/
publish_model/recipes) are invisible to PyInstaller analysis, so
their stdlib imports were never bundled. `packaging/modelforge.spec`
now declares them as `hiddenimports` (plus `lzma`/`zlib` for tarball
extraction in `--install-blender`). Verified artifacts:
`modelforge` Linux binary (18.7 MB) and `modelforge.exe` Windows
binary (8.6 MB). The CI smoke proves the bare-machine story:
checksum-verified portable-Blender download via
`--install-blender`, cache resolution via `--blender-path`, and a
real Linux generation through the bundled `agent_generate`.

Desktop needed one fix: the bundler rejected bundle category
`Graphics` (valid value: `Graphics and Design`) — surfaced via
build-log annotations after a successful compile; a Rust cache
(Swatinem/rust-cache) now keeps rebuilds fast. Verified artifact:
`modelforge-windows-installer` NSIS setup (193.7 MB including the
staged gallery). The installer is unsigned (SmartScreen warning on
first run); signing and final icon artwork (current icons are
generated placeholders) remain follow-up decisions.

### 10.41 Release workflow + v0.1.0 published (2026-12-31)

`release.yml` turns the verified builds into downloadable assets:
one dispatch stamps the version into `desktop/package.json`,
`tauri.conf.json` and `Cargo.toml` ([package] only — dependency
versions untouched, simulation-tested), builds the Windows
installer and both headless binaries (with bundle smoke tests),
and creates a GitHub Release (draft by default). v0.1.0 was
created as a draft, verified via the releases API — assets
`modelforge-0.1.0-windows-setup.exe` (193.7 MB),
`modelforge-0.1.0-linux-x64` (18.9 MB) and
`modelforge-0.1.0-windows-x64.exe` (8.8 MB) — then published:
https://github.com/AndrexTheDev/3d-model-generator/releases/tag/v0.1.0
Two release-job bugs were found and fixed en route: `gh` could not
resolve the repository without a checkout ("not a git repository")
— fixed by pinning `GH_REPO`; and the headless asset names carried
a doubled `modelforge-` prefix (a parallel same-file edit had
clobbered the matrix fix — the misnamed first draft was deleted
and the release re-dispatched). Draft releases 404 on tag lookup
by design; publishing creates the tag ref. A fresh API attempt to
enable GitHub Pages still returns 403 ("Resource not accessible by
integration"), so that remains a manual repo setting; until then
the deploy jobs fail after otherwise successful builds/publishes,
as before.

### 10.42 Final desktop icon + CI site smoke (2026-12-31)

The desktop icons are no longer placeholders: they are generated
from the site favicon's visual language — an orange-to-pink
diagonal gradient (`#ff8c42` → `#ff5e7a`) rounded tile with a white
isometric cube wireframe — exported at 32/128/256 px plus a
multi-size ICO. Verified by desktop build run 53285118540
(installer artifact 193,737,365 bytes). Note the published v0.1.0
installer still carries the placeholder icons; the final artwork
ships with the next release build.

The CI `checks` job now also serves `docs/` locally and asserts
HTTP 200 for `/`, `index.html`, `sw.js`, `manifest.webmanifest`,
`models/index.json`, the vendored three.js module and `favicon.svg`,
plus the `glTF` magic bytes of the first gallery GLB (run
53285116327, checks + build-smoke green). One implementation
detail mattered: the GLB probe downloads to a temp file before
`head -c 4`, because `curl | head` dies on SIGPIPE under
`pipefail` (caught by the local rehearsal of the step). This is
the deployment-readiness gate for GitHub Pages: the same tree that
passes locally/CI is what the deploy workflow will publish once
the maintainer enables Pages in repo settings (API still 403, as
documented in §10.41).

### 10.43 Systematic beta test of the whole application (2026-12-30)

A full heart-and-kidneys pass over every subsystem, each block
verified with reproduced evidence rather than assumed green:

- **Python core:** 66 unit tests + `py_compile`; combinatorial sweep
  of all 132 generator×preset×clip combinations and 270 parameter
  extreme cases; hostile-input fuzzing of `normalize_recipe`
  (out-of-range/NaN/inf/wrong-type values, unknown generators,
  `../../` names, script-tag names) — no crashes, everything clamped
  or defaulted, and web-side `escapeHtml` covers gallery names.
- **Real Blender builds (bpy 5.0.1):** all 8 generators at low, all
  33 animation clips (each GLB carries exactly its named clip),
  30 feature combinations (all 9 outfits, beard/glasses, wings/
  mane/tail styles, bullbar/roof box, blade styles, shield shapes,
  root motion, Draco), 4 shipped examples, and the high preset —
  which reproduced the gallery Demo Hero (High) exactly
  (283,200 triangles, deterministic). Root-motion walk measured
  −4.461 m pelvis travel via Blender GLB import vs 0.0 m in-place;
  Draco output carries `KHR_draco_mesh_compression` at ~half size.
- **Web PWA (headless Chromium, desktop + mobile viewports):**
  generator/preset/clip switching, sliders/name/seed, save/load/
  delete designs, corrupted share links, share-link restore,
  valid + invalid file imports, offline `.glb` builds for all
  8 generators (magic + strict external validation of walk/drive
  exports), multi-preset offline build, gallery rendering and
  GLB viewing, token save/clear, dispatch-without-token messaging,
  service-worker offline reload — all with zero console errors on
  the happy paths.
- **Gallery & static assets:** all entries strict-validated
  (`validate_glb --strict`), SHA-256/size/index consistency, no
  orphan directories, SW precache manifest (21 assets) and HTML
  references all resolve, manifest/favicon present, desktop
  version consistent across `package.json`/`tauri.conf.json`/
  `Cargo.toml` and final icons correctly sized, all 7 workflow
  YAMLs parse, README links resolve.

Six findings (F1–F6), each fixed and re-verified in the same pass:

- **F1 (CLI silent failures):** `agent_generate.py`/`make_recipe.py`
  `--set`/`--params-json` silently ignored unknown keys and invalid
  enum values (exit 0, default model built — this pass initially
  produced false "passes" for `backpack=twin_tanks`, `mane=true`,
  `body_style=suv`). New `recipes.explicit_param_errors()` validates
  explicit params strictly (unknown key / enum / type / non-finite /
  out-of-range / color) in both CLIs; agent contract returns the
  `invalid_arguments` JSON payload (exit 1), including for broken
  `--params-json` instead of a traceback. Untrusted recipe files keep
  the tolerant `normalize_recipe` behaviour. +9 regression tests
  (75 total, all green).
- **F2 (preview hair hid the face):** the browser preview's uniform
  hair/helm/hood sphere caps (thetaLength ~2.0–2.2) covered forehead
  and eyes, so the default character appeared faceless/back-facing.
  Caps are now tilted backwards (`rotation.x` −0.4 hair, −0.65 helm,
  −0.55 hood) with shorter thetaLength, putting the front hairline
  above brows/eyes while keeping back/side coverage. Verified by
  screenshots for short/curly/long hair, armor and rogue. Blender
  builds were never affected.
- **F3 (NaN clamp):** a NaN float param clamped to the range maximum
  instead of the default (`max(lo, min(hi, nan))`); now falls back
  to the spec default (±inf still clamps to the bound).
- **F4 (car wheel animations fragmented):** Blender `drive` GLBs
  exported 5 animations — `drive` plus per-wheel `Wheel.NAction`
  clips — so single-clip playback (web viewer default) showed
  static wheels. `finish_and_export` now merges all extra
  animations into the named clip post-export (dedup by node+path),
  the same proven pattern as the MPFB morph merge. Verified: drive
  builds as one 8-channel clip targeting body + all 4 wheels;
  existing gallery cars regenerate on their next publish.
- **F5 (escaping):** saved-design list interpolated generator/
  preset/seed unescaped (name already was); all values now pass
  through `escapeHtml`, as does the local-gallery thumbnail URL.
- **F6 (contrast):** `--faint` small-note text sat at 3.5–3.9:1
  (below WCAG AA 4.5:1); raised to `#8494ab` (5.7:1 on panels).

Also merged `main` back into the working branch during the pass
(gallery 35 → 37 entries; both new models strict-validate).
Service-worker cache bumped to `modelforge-v8`. Known remaining
items outside this pass (unchanged): GitHub Pages still needs the
manual repo-settings enable (API 403), v0.1.0's installer predates
the final icons (next release), existing gallery car GLBs keep
their `Wheel.*` clips until regenerated, and desktop installers
remain unsigned.

### 10.44 GitHub Pages dropped — desktop application is the product (2026-12-30)

Decision: **no hosted deployment anymore.** ModelForge is distributed
exclusively as a desktop application — the Windows Tauri GUI plus the
Linux/Windows headless CLI from GitHub Releases (§10.39/§10.40) — which
is the distribution agreed earlier and now made the only one. This
supersedes the Pages-related open items left in earlier sections
(§10.38's failing `deploy-pages` job, §10.41/§10.42's "enable Pages in
settings" follow-ups, §10.43's closing note): they are resolved by
removal, not by enabling anything. Historical sections remain as the
record of how the project got here; current-state statements in the
README and in §1/§9 above describe the desktop product.

Changes in this pass:

- **Workflows:** `.github/workflows/pages.yml` deleted; the
  `deploy-pages` job removed from `generate.yml` (publishing into
  `docs/models/` stays — the gallery ships inside the desktop app and
  the next installer/release picks new models up). No workflow deploys
  a website anymore, so no run can fail on Pages being disabled.
- **Release notes** (`release.yml`): the "enable GitHub Pages" paragraph
  replaced with the desktop-first distribution text.
- **README:** quick start rewritten around downloading the installer /
  headless binaries from Releases (or serving `docs/` locally for
  development); "Live site" note, Pages troubleshooting entries and
  phone-first claims removed; roadmap updated (§9/README are the same
  decision). A stale "Blender 4.5" mention and the incorrect `file://`
  serving claim were corrected along the way (pinned build is 5.0.1;
  serve over localhost HTTP).
- **App surface:** `detectRepo()` no longer sniffs a `github.io` origin
  (there is none) and defaults to upstream with editable owner/repo
  fields for forks; token-panel help and footer text now describe the
  desktop app and the bundled gallery. `docs/` remains the app shell:
  staged verbatim into Tauri (`desktop/www/`), servable locally for
  development, service worker retained for the browser-served case.
- **Gallery growth model:** CI-published models accumulate in-repo and
  reach users with the next desktop build/release (the staged gallery
  is already ~270 MB / 38 models in the installer) instead of via a
  redeployed website. Release cadence therefore also becomes the
  gallery-update cadence; on-demand gallery download remains a future
  option if installer size becomes a problem.

Verified after the change: all workflows parse as YAML, unit tests
green, JS syntax ok, and a repo-wide grep finds "Pages" only in the
dated historical sections (§2/§10.x evaluations) and in this decision
record. Next systematic step after this cleanup: cut **v0.1.1** so the
final icons (§10.42) and the §10.43 beta fixes ship in the published
Windows installer and headless binaries.

### 10.45 Release v0.1.1 published — final icons + beta fixes (2026-12-30)

The next systematic step named in §10.44 is done: `release.yml` run
53301894957 on `main` (3e1f642, after PR #18) built all three binaries
successfully (version stamping, desktop, headless Linux+Windows with
bundle smoke, release job) and created draft release 507635606, which
was verified via the API and published:
https://github.com/AndrexTheDev/3d-model-generator/releases/tag/v0.1.1

Assets (all `uploaded`, correct non-doubled names):

- `modelforge-0.1.1-windows-setup.exe` (196,806,929 bytes) — now carries
  the **final branded icons** (§10.42), the §10.43 beta fixes (preview
  hair, escaping, SW v8) and the §10.44 desktop-first app text, with
  the bundled gallery at 38 models;
- `modelforge-0.1.1-linux-x64` (18,880,440 bytes) — headless CLI
  including the strict `--set` validation (F1);
- `modelforge-0.1.1-windows-x64.exe` (8,791,404 bytes).

This supersedes the §10.42 note that v0.1.0's installer still carried
placeholder icons. Release notes are desktop-first (no Pages mention).
Remaining distribution items: code signing for the installer
(SmartScreen warning until then) and gallery-car regeneration for the
F4 wheel-clip merge on next publish of those models.
