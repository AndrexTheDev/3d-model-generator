// ModelForge 3D service worker — makes the whole app work offline after
// the first visit. The app shell and the vendored three.js engine are
// precached; everything else same-origin is stale-while-revalidate.
const CACHE = "modelforge-v8"; // bumped for the §10.43 beta fixes (preview hair, escaping)
const ASSETS = [
  "./",
  "index.html",
  "css/styles.css",
  "js/app.js",
  "js/params.js",
  "js/preview.js",
  "favicon.svg",
  "manifest.webmanifest",
  "models/index.json",
  "vendor/three/three.module.min.js",
  "vendor/three/addons/controls/OrbitControls.js",
  "vendor/three/addons/loaders/GLTFLoader.js",
  "vendor/three/addons/loaders/DRACOLoader.js",
  "vendor/three/addons/exporters/GLTFExporter.js",
  "vendor/three/addons/loaders/OBJLoader.js",
  "vendor/three/addons/geometries/RoundedBoxGeometry.js",
  "vendor/three/addons/environments/RoomEnvironment.js",
  "vendor/three/addons/utils/BufferGeometryUtils.js",
  "vendor/three/libs/draco/gltf/draco_decoder.js",
  "vendor/three/libs/draco/gltf/draco_wasm_wrapper.js",
  "vendor/three/libs/draco/gltf/draco_decoder.wasm",
];

// NOTE: no skipWaiting() here — a new version waits until the user accepts
// the in-app update banner (see initServiceWorker in js/app.js), so an
// in-progress design is never lost to a surprise reload. First installs
// (no incumbent worker) still activate immediately.
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(ASSETS))
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return; // GitHub API etc.: not ours to cache
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const cached = await cache.match(request, { ignoreSearch: true });
      const network = fetch(request)
        .then((response) => {
          if (response && response.ok) cache.put(request, response.clone());
          return response;
        })
        .catch(() => cached);
      // Stale-while-revalidate: serve cache instantly, refresh in background.
      return cached || network;
    })
  );
});
