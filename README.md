# ModelForge 3D — Free Procedural 3D Model Generator

Create your own procedural **3D models with animation** — characters, robots,
creatures, cars, swords, trees, rocks and crystals — designed in your browser
and built as ready-to-use **GLB** files. Two ways to build, both free:

- **Offline build (instant, on your device):** the app exports a real
  `.glb` with baked animation immediately — no account, no server, fully
  offline in the desktop app (the same app shell also runs in a browser
  when served locally). You can also open your own `.glb`/`.obj` models
  and recipe files from your device (drag & drop) and keep everything in
  a local on-device gallery.
- **Blender build (optional, higher detail):** GitHub Actions runs headless
  Blender and publishes the detailed model back into the bundled gallery.

- **100% free**: GitHub Actions builds (public repo) + Blender (GPL) + vendored three.js (MIT). No accounts on third-party services, no paid APIs.
- **Desktop app**: ModelForge is a Windows desktop application (Tauri) with a headless CLI for Linux and Windows — see [Releases](https://github.com/AndrexTheDev/3d-model-generator/releases). There is no hosted website (§10.44); the app shell in `docs/` runs inside the desktop app and can be served locally for development.
- **Open source** (MIT): every generator is plain Python (`bpy`), every recipe is a small JSON file you own.
- **Mobile & desktop layouts**: the app shell is a single-page app with a touch-first tab layout on small screens and a three-column studio layout on desktop.

---

## Quick start

### 1. Get the app (one time)

ModelForge is distributed as desktop binaries from the
[GitHub Releases page](https://github.com/AndrexTheDev/3d-model-generator/releases)
— no web hosting is involved (§10.44):

- **Windows:** download `modelforge-<version>-windows-setup.exe` and run
  the installer (unsigned — SmartScreen: *More info → Run anyway*).
  Linux GUI users: none by design — use the headless CLI below.
- **Linux/Windows headless:** download `modelforge-<version>-linux-x64`
  (or `-windows-x64.exe`), run `--install-blender` once, then generate
  from scripts (see *Headless mode* further down).
- **From source / development:** serve the app shell locally with
  `python3 -m http.server --directory docs`, or build the desktop app
  with `npm ci && npm run tauri build` inside `desktop/` (§10.39).

### 2. Design a model

Open the app, pick a generator (Character is the flagship), tweak sliders,
choose a preset and an animation clip. The centre viewport is a live preview.

### 3. Build it

**Offline (recommended, instant):** press **Build offline in this browser**
(the desktop app's WebView). It exports the model as a `.glb` (with the
selected animation baked in) and downloads it — no GitHub account, no
connection needed. Models you build or import this way are kept in the
**“On this device”** gallery (IndexedDB) and can be re-opened, downloaded
again or deleted at any time.

**High-quality Blender build (optional):** tick *Compress with Draco* for a
~30 % smaller .glb (measured: 4.8 MB → 3.3 MB on the sample character;
the site viewer ships the Draco decoder locally). Then connect a GitHub token once (Build panel →
“Connect GitHub”). Create a *fine-grained* personal token scoped to this repo
with **Actions: Read/write** and **Contents: Read/write**. It is stored only
in your browser and is used solely to call `api.github.com` to start the
*Generate 3D Model* workflow.

**Manual (no token):** click **Download recipe**, upload it as
`requests/latest.json` in your repo (GitHub → “Add file” → “Upload files”),
and commit. The push triggers the same workflow; the finished model is
committed into the in-repo gallery (`docs/models/`) a few minutes later
and ships with the next desktop build/release.

The build downloads the official Blender portable build (cached between
runs, SHA-256 verified), runs `blender/generate.py` headless, validates
the GLB, uploads artifacts (GLB + `.blend` + metadata), and commits the
model into `docs/models/`. Nothing is rendered on a GPU — GitHub’s free
runners are CPU-only, by design.

---

## What you can build

| Generator | Highlights | Animation clips |
|---|---|---|
| **Character** | Parametric body (height, muscle, proportions), shaped head/jaw/nose, eyes/brows/mouth, 7 hairstyles, optional beard (short/full) and glasses (round/square/shades), 9 outfits (casual, sport, formal with blazer, fantasy tunic+boots, armor+helmet, dress, sci-fi suit, rogue with hood + cape, mage robe + pointed hat), PBR skin/fabric/metal textures | idle, walk, run, wave, jump, dance, sit, talk |
| **Robot** | Mechanical humanoid, round/box/visor head, glowing visor & core, antenna, claw or blaster arms, biped or digitigrade legs, backpack styles (none/box/twin tanks) | idle, walk, wave, jump, dance |
| **Creature** | Quadruped with neck/head/tail/leg rig, pointy/floppy/round ears, horns or branching antlers, back spikes, belly patch, optional flapping wings (small/large), tail styles (none/short/long/club/spade), optional mane ridge | idle, walk, run, sit, jump |
| **Car** | Sedan / SUV / sports / pickup (open bed), glass cabin, lights, mirrors, spoiler, optional bull bar + roof box, detailed wheels | idle, drive, turntable |
| **Sword** | Diamond-section blade (straight / curved / dagger styles), cross/round/gem guards, wrapped grip, gem pommel | idle, spin, float |
| **Shield** | Round / kite / heater / tower plate with curved face, metal rim, dome or spike boss, painted emblem (cross / stripe / disc) | idle, spin, float |
| **Tree** | Recursive branches, leafy / pine / cherry / autumn styles | idle, sway, spin |
| **Rock & Crystal** | Jagged rock, single crystal, or crystal cluster on a rock base | idle, spin, float |

All characters/robots/creatures are skinned to a real armature with
procedurally keyframed animation (no mocap files, nothing to license). Props
animate on a single root node, so every GLB contains exactly the clip you
picked. Walk/run can optionally use **root motion** (Motion group in the customiser): the model actually travels forward over the clip instead of walking in place — in both the offline export and the Blender build.

### Quality presets

| Preset | Subdivision | Radial segs | Textures | Typical character size* |
|---|---|---|---|---|
| **Low** | 1 | 12 | 512 px | ~35k tris — mobile games, fast iteration |
| **Medium** | 1 | 20 | 1024 px | ~45–90k tris — desktop games, AR, previz |
| **High** | 2 | 32 | 2048 px | up to ~400k tris — close-ups; large files |
| **Ultra** | 2 | 44 | 2048 px | up to ~700k tris — maximum detail; slow builds |

\* Counts vary strongly by generator (a low-preset sword is ~1k tris).
Start with **Medium**; pick **High/Ultra** when you need close-up detail.

---

## How it works

```
App (Windows desktop shell / locally served browser shell)
  ├─ OFFLINE: three.js builds the model → pose sampling bakes the animation
  │            → GLTFExporter writes .glb → download + IndexedDB gallery
  ├─ IMPORT:   your own .glb/.gltf/.obj/.json files (picker / drag & drop)
  │  recipe JSON  ── workflow_dispatch (token) ──┐
  │                or push requests/*.json ──────┤
  ▼                                               ▼
GitHub Actions (ubuntu, free CPU runner)
  ├─ download + checksum-verify Blender 4.5 (cached)
  ├─ blender --background --python blender/generate.py -- --recipe …
  │     ├─ generators build meshes, armature, weights, PBR textures
  │     └─ procedural animation keyframes
  ├─ tools/validate_glb.py  (structure, skin, animation checks)
  ├─ upload artifacts (GLB, .blend, metadata, validation.json)
  └─ tools/publish_model.py → docs/models/<id>/ + index.json (bundled gallery)
  ▼
Bundled gallery (ships in the desktop app): view the GLB in 3D and download it
```

The core design rule: **the recipe is the contract**. The app, the JSON
schema (`schema/recipe.schema.json`), the Python validator
(`blender/recipes.py`) and the Blender generators all describe the same
parameters, ranges and defaults. A recipe built in the app produces the
identical model via the headless CLI or in CI.

Deeper rationale, component evaluations (MPFB2, Mixamo, paid generators,
render engines…), measured budgets and pitfalls are documented in
**[docs/PIPELINE.md](docs/PIPELINE.md)**.

---

## Run it locally (optional)

You only need local tools if you want to iterate on the generators themselves.

**App preview (local serving)**

```bash
python3 -m http.server 8000 --directory docs   # then open http://localhost:8000
```

three.js is **vendored** under `docs/vendor/` (no CDN), and `docs/sw.js`
caches the app shell — after the first load everything also works offline.
Serve over `http://localhost` (or the desktop app) — ES modules and the
service worker do not run from plain `file://`.

**Generate a model**

With a Blender binary (4.2+; 4.5 LTS in CI):

```bash
blender --background --factory-startup --python blender/generate.py -- \
  --recipe examples/hero-character.json --output-dir out
```

Or with the `bpy` PyPI module (no Blender install; needs the usual X11/GL
system libraries on Linux even headless):

```bash
pip install bpy
python blender/generate.py --recipe examples/hero-character.json --output-dir out
python3 tools/validate_glb.py out/hero-character.glb --strict
```

**Make a recipe from the CLI**

```bash
python3 tools/make_recipe.py --generator character --preset high \
  --name "Forest Hero" --seed 7 --animation walk \
  --set height=1.9 --set outfit=fantasy --out requests/latest.json
```

**Render a quick preview image** (local QA, Cycles CPU):

```bash
python tools/render_preview.py --blend out/hero-character.blend \
  --output preview.png --frame 20 --angle three-quarter
```

**Tests** (no Blender needed):

```bash
python3 -m unittest discover -s tests -v
```

---

## Headless mode (scripts & AI agents)

The whole pipeline also runs from the terminal with **no GPU, no browser
and no GitHub Actions** — designed for AI agents in sandboxes. You need
Python 3.10+ and Blender in headless form: either the CPU-only `bpy`
wheel (`pip install bpy`) or a `blender` binary on your `PATH`.

```bash
# generate + validate + thumbnail in one command
python3 tools/agent_generate.py --generator character --preset medium \
    --set glasses=round --set beard=full --thumbnail --out-dir out/hero

# recipe-only check (no Blender needed), machine-readable result
python3 tools/agent_generate.py --dry-run --generator car --set bullbar=true

# discover the schema first (no Blender needed, pure JSON introspection)
python3 tools/agent_generate.py --list-generators
python3 tools/agent_generate.py --describe character

# named profiles (CLI flags override profile values)
python3 tools/agent_generate.py --list-profiles
python3 tools/agent_generate.py --profile knight --thumbnail --out-dir out/knight

# batch: 4 seeded random creatures, published to the gallery
python3 tools/agent_generate.py --generator creature --preset medium \
    --seed 100 --count 4 --random-params --publish
```

Progress goes to stderr; stdout is a single JSON object
(`status`/`environment`/`results[]`), and exit codes are `0` ok,
`1` generation/validation failure, `2` no Blender found. Full contract
and design notes: `docs/PIPELINE.md` §10.15/§10.17.

**Standalone `modelforge` binary (Linux + Windows):**
`tools/modelforge_cli.py` is a stdlib-only launcher around the same
pipeline — it finds Blender ($BLENDER_BIN → PATH → per-user cache) or
downloads the official portable build checksum-verified on first use,
so a bare machine needs nothing but the binary:

```bash
modelforge --install-blender        # one-time, ~350 MB into the user cache
modelforge --generator rock --preset low --seed 7 --out-dir out/rock
```

It is frozen with PyInstaller (`packaging/modelforge.spec`); CI
builds the Linux + Windows binaries in `.github/workflows/headless.yml`.

## Desktop app (Windows, Tauri)

`desktop/` contains a Tauri 2 shell around this same web app (staged
verbatim from `docs/`, gallery included — fully offline, no network,
same generators and local gallery as the browser version). Build the
NSIS installer with `npm ci && npm run tauri build` inside `desktop/`
(CI: `.github/workflows/desktop.yml` on `windows-latest`). Linux
users use the standalone headless CLI above instead (by decision, the
desktop shell is Windows-only). Details: `docs/PIPELINE.md`
§10.39–10.45 and `desktop/README.md`. Binaries for every release
(Windows installer + Linux/Windows headless CLI) are attached on the
[GitHub Releases page](https://github.com/AndrexTheDev/3d-model-generator/releases)
— or build your own with `.github/workflows/release.yml`.

## Repository layout

```
docs/                  app shell (staged into the desktop app; serve locally for dev)
  index.html           single-page app shell
  css/styles.css       responsive studio UI (mobile tabs / desktop grid)
  js/params.js         parameter definitions (mirror of blender/recipes.py)
  js/preview.js        three.js live preview + GLB viewer
  js/app.js            UI, recipes, offline build/import, local gallery, token dispatch, gallery
  sw.js                service worker (offline cache)
  vendor/three/        vendored three.js + addons (no CDN dependency)
  models/              published GLBs + index.json (written by CI)
  PIPELINE.md          pipeline research & design decisions
blender/               Blender-side generators (pure bpy Python)
  recipes.py           presets, parameter specs, validation/clamping
  common.py            mesh builders, PBR texture generation, skinning, export
  humanoid.py          character generator + skeleton animation (shared with robot)
  robot.py  creature.py  car.py  props.py (sword/tree/rock)
  generate.py          headless entry point
tools/                 validate_glb.py · publish_model.py · make_recipe.py · render_preview.py · agent_generate.py (headless CLI)
schema/                recipe.schema.json (generated from recipes.py)
examples/              ready-made recipes
requests/              drop a recipe here (latest.json) to trigger a build by push
tests/                 unit tests (recipes, GLB validator, publisher, schema/web sync, agent CLI)
.github/workflows/     generate.yml · ci.yml · desktop.yml · headless.yml · release.yml · photoreal.yml
```

---

## Components & licences

| Component | Licence | Role |
|---|---|---|
| Blender 4.5 LTS (runner download) | GPLv3 | Headless modelling, rigging, animation, glTF export |
| three.js (vendored in `docs/vendor/`) | MIT | Browser preview, offline GLB export, gallery viewer |
| This repository’s code | MIT | Generators, workflows, desktop app |
| Generated GLB models | Yours to use freely (CC0-style) | Produced from procedural code + your parameters |
| GitHub Actions | GitHub free tier (public repos) | CI builds + release binaries (no hosting — §10.44) |

Deliberately **not** used: paid model generators (per-model API fees),
Mixamo (account-bound, no-redistribution terms), GPU render farms. The
optional MPFB2/MakeHuman character backend (GPL code, CC0 core assets) is an
opt-in enhancer — its first CI run is green since 2026-12-31 (install → build
→ strict-validate → artifact, see `docs/PIPELINE.md` §10.16) — it is not a
runtime dependency, so builds stay reproducible and asset-free.

---

## Security notes

- The app has **no server of its own**. Builds are started either by your
  own fine-grained token (stored only in the app’s local storage, scoped
  to this single repository) or by you pushing a recipe file.
- Never commit a token. `.gitignore` blocks token-like files; CI publishes
  models with the built-in `GITHUB_TOKEN` only.
- Recipes are validated and clamped server-side (in Blender) against the
  schema ranges, so a crafted recipe cannot make the generator allocate
  unbounded geometry.

## Honest limitations

- The browser preview — and the **offline .glb export** — use three.js
  geometry: very good for stylised models/games and instant sharing, but
  without subdivision surfaces or baked PBR textures. For maximum detail
  (subdivision smoothing, generated PBR texture maps, skinned meshes) use the optional Blender
  build; it is no longer required to get a usable model.
- Characters are *stylised-realistic* (smooth subdivided forms, PBR
  textures), not photoreal scanned humans. For photoreal parametric humans,
  the experimental MPFB2 pipeline (`Generate photoreal human` workflow,
  `docs/PIPELINE.md` §10.9–10.45) produces a dressed, rigged MakeHuman
  character (official CC0 assets) with baked idle/walk/run/jump/wave/sit/
  dance/talk clips, optional root motion, and facial-expression morph
  targets (smile/sad/angry/surprised; optional ARKit faceunits01 pack
  adds all 52 channels incl. brow/eye mesh follow; optional
  viseme packs animate the talk clip's mouth, and wave ramps
  expressions in/out).
- CI proves the GLB is structurally valid; it does not render thumbnails
  (free runners have no GPU). Use the gallery’s 3D view — or
  `tools/render_preview.py` locally — for visual checks.
- High/Ultra characters can reach several hundred thousand triangles and
  tens of MB. That is fine for hero assets; keep Low/Medium for games/mobile.

## Troubleshooting

- **`generate.yml` not found (404) when dispatching** — owner/repo in the
  token panel must point at the repo that contains
  `.github/workflows/generate.yml`, and the workflow must exist on `main`.
- **401/403 on build** — recreate the fine-grained token with *Actions
  (read/write)* + *Contents (read/write)* for this repo only.
- **Model missing from the bundled gallery** — published models land in
  `docs/models/` in the repo; already-installed desktop apps pick them up
  with the next release/build (then press *Refresh gallery*).
- **Blank app when serving `docs/` locally** — serve over HTTP
  (`python3 -m http.server --directory docs`), not `file://` (ES modules
  and the service worker require http). The desktop app needs no server.
- **Blender download fails** — the workflow verifies the official
  `download.blender.org` checksum; a changed/missing patch version fails
  loudly. Pick a released version in the workflow’s `blender_version` input
  (default 5.0.1).

## Roadmap

- ~~GitHub Pages hosting~~ — dropped (§10.44): ModelForge is a Windows
  desktop app (Tauri) + Linux/Windows headless CLI, distributed via
  GitHub Releases. No hosted deployment; gallery updates ship with
  releases/builds.
- ~~Regular release with final artwork~~ — done: **v0.1.1** published
  (§10.45) with final icons, §10.43 beta fixes and a 38-model gallery.
  Further releases bundle fresh gallery content the same way.
- Code signing for the Windows installer (currently unsigned →
  SmartScreen warning) and, later, in-app update checks.
- Optional MPFB2 backend for photoreal parametric humans (same recipe interface).
- ~~Draco-compressed GLB option~~ — done: opt-in checkbox for Blender builds; vendored decoder in the viewer (offline-capable).
- ~~One-click multi-preset builds (Low+Medium+High in a single run).~~ — done: `presets` input on `generate.yml` builds + publishes all variants in one run (§10.38).
- Forward-moving walk/run variants with root motion; more creature types.
- Optional in-CI preview renders via software rasterisation.
- Headless CLI for scripts/AI agents (no GPU, no browser): `tools/agent_generate.py` — done (see *Headless mode* below). A Linux GUI shell is explicitly not planned — Linux users get the full generator surface via the CLI.

## Contributing

Issues and PRs welcome. Keep generator code dependency-free (Blender’s
bundled Python + numpy only), keep `blender/recipes.py`, `docs/js/params.js`
and `schema/recipe.schema.json` in sync, and run the unit tests before
opening a PR.

## Licence

MIT for everything in this repository (see `LICENSE`). Blender itself is
GPLv3; models you generate are yours.
