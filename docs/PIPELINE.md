# Pipeline research & design decisions

This document records how the pipeline was chosen: which free components were
evaluated, what was rejected and why, and the measured budgets behind the
quality presets. It is the “why” companion to the [README](../README.md).

## 1. Requirements distilled

1. **Zero recurring cost.** Everything must run on free tiers forever:
   GitHub Pages (static hosting) + GitHub Actions (CI) + open-source tools.
2. **Phone-first.** The designer may only have a phone. The phone can never
   run Blender (no mobile Blender exists), so *all* heavy work is delegated
   to CI and the phone only produces a small recipe + views the result.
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
   version (default 4.5.0 LTS), verified against the official `.sha256`,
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

1. **MPFB2 backend (optional)** — detect a pinned MPFB2 + system-assets pack
   in the Blender cache; run a headless script that builds the human from
   the same recipe fields (height/weight/muscle/skin/hair/clothes/rig =
   GameEngine) and then reuse this pipeline’s animation/export. Feature-flagged
   so default builds remain asset-free.
2. **Draco compression** toggle for distribution-sized GLBs (viewer already
   handles it via three.js `DRACOLoader`).
3. **Multi-preset build** — one workflow run emitting Low+Medium+High.
4. **Root-motion walk/run** variants and a winged creature; more outfits.
5. **In-CI thumbnails** via software rasterisation (e.g. headless
   `trender`-style GLB rendering) once worth the complexity.

## 10. References

- Blender glTF exporter documentation (apply modifiers, animation modes).
- MakeHuman Community — MPFB 2 documentation & licensing (GPL code, CC0 core
  assets): <https://static.makehumancommunity.org/mpfb/>
- glTF 2.0 specification (Khronos).
- GitHub docs: Pages limits; Actions `GITHUB_TOKEN` event behaviour;
  fine-grained PAT repository permissions.
