// Stage the static site (docs/) into desktop/www for the Tauri bundle.
// Everything is copied verbatim (including the gallery models under
// docs/models) so the desktop app behaves exactly like the offline PWA.
// Re-run before every build (wired as beforeBuildCommand/beforeDevCommand).
// desktop/www is generated output and intentionally gitignored.
import { cpSync, existsSync, readdirSync, rmSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const desktopDir = join(here, "..");
const src = join(desktopDir, "..", "docs");
const dest = join(desktopDir, "www");

if (!existsSync(join(src, "index.html"))) {
  throw new Error(`docs/index.html not found at ${src} (run from a full checkout)`);
}
rmSync(dest, { recursive: true, force: true });
cpSync(src, dest, { recursive: true });

let files = 0;
let bytes = 0;
const walk = (dir) => {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, entry.name);
    if (entry.isDirectory()) walk(p);
    else { files += 1; bytes += statSync(p).size; }
  }
};
walk(dest);
console.log(`staged docs/ -> desktop/www (${files} files, ${(bytes / 1e6).toFixed(1)} MB)`);
