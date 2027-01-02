# ModelForge 3D — Desktop app (Tauri, Windows)

A native Windows shell (Tauri 2) around the app shell in `../docs`
(the primary product surface since §10.44 — there is no hosted
website anymore). The frontend is staged verbatim into `www/` by
`scripts/prepare.mjs` (including the bundled gallery models), so the
desktop app is fully offline: full generator, local gallery
(IndexedDB), GLB export — no network needed.

Windows-only by design decision: Linux users get the powerful path via
the standalone headless CLI (`modelforge`, see `../packaging/` and
`docs/PIPELINE.md` §10.39), which also runs on Windows.

## Build (Windows)

Prerequisites: [Rust](https://rustup.rs) (stable, MSVC toolchain),
Node.js 20+, and the WebView2 runtime (preinstalled on Windows 11;
the NSIS installer can bundle the bootstrapper when enabled).

```powershell
cd desktop
npm ci
npm run tauri build
```

Output: `src-tauri/target/release/bundle/nsis/ModelForge 3D_<version>_x64-setup.exe`.

CI builds the installer on GitHub Actions (`windows-latest`, see
`.github/workflows/desktop.yml`) and uploads it as a workflow artifact.

## Develop

```powershell
cd desktop
npm ci
npm run tauri dev
```

`beforeDevCommand` stages `www/` and serves it on
<http://localhost:1420>; `tauri dev` opens the shell against it.

## Notes

- `www/` and `node_modules/` are generated — gitignored, never commit.
- The staged gallery makes the installer large (~the size of
  `docs/models`, currently ~260 MB uncompressed). A future version may
  download gallery models on demand instead of bundling them.
- The installer is currently unsigned, so Windows SmartScreen shows a
  warning on first run. Code signing requires a certificate (phase 2).
- Icons in `src-tauri/icons/` carry the final branded artwork
  (favicon-matching orange-to-pink gradient tile, white cube
  wireframe), generated at 32/128/256 px plus a multi-size ICO.
