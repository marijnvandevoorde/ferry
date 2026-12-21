// Windows: takes the Microsoft Store screenshots of the real app (docs/microsoft-store.md), on a PC or the
// GitHub runner (.github/workflows/msix.yml, screenshots=true).
//   pnpm run sidecar && pnpm tauri build --no-bundle && node scripts/windows-screenshots.mjs <out dir>
// The camera is the mock Ricoh GR III (scripts/mock-cameras/server.py) with the CC0 photos the Mac screenshots use
// (scripts/screenshot-photos). The script starts the release build with WebView2's remote debugging on, clicks
// through the UI over the DevTools protocol like a user would, and captures the window (capture-window.ps1).
import { spawn, spawnSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, utimesSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const out = resolve(process.argv[2] ?? "screenshots");
const app = join(import.meta.dirname, "..");
const root = join(app, "..", "..");
const exe = join(app, "src-tauri", "target", "release", "ferry.exe");
const port = 18765;
const devtools = 9222;
mkdirSync(out, { recursive: true });

// A card with the photos, taken over two days so the gallery shows its day headers.
const card = mkdtempSync(join(tmpdir(), "ferry-card-"));
const dcim = join(card, "DCIM", "100RICOH");
mkdirSync(dcim, { recursive: true });
const photos = readdirSync(join(root, "scripts", "screenshot-photos")).filter((f) => f.endsWith(".jpg")).sort();
photos.forEach((photo, i) => {
  const file = join(dcim, `R${String(i + 1).padStart(7, "0")}.JPG`);
  copyFileSync(join(root, "scripts", "screenshot-photos", photo), file);
  const day = i < 6 ? "2026-11-28" : "2026-11-29";
  const when = new Date(`${day}T${String(9 + (i % 6)).padStart(2, "0")}:${String((i * 7) % 60).padStart(2, "0")}:00`);
  utimesSync(file, when, when);
});

const children = [];
process.on("exit", () => children.forEach((c) => c.kill()));
const shots = [];
let ferry, page;

// 1. The connect screen, as a user first sees it: no camera address given, Ferry looks for one by itself.
await launch({});
await until("!document.getElementById('connect').hidden && document.getElementById('connect-title').textContent.length > 0", "the connect screen");
await sleep(3000);
// Between attempts, not while Ferry is trying an address.
await until("!document.getElementById('connect-subtitle').textContent.includes('Talking to')", "Ferry to stop trying an address");
await shot("1-connect");

// From here on Ferry talks to the mock camera.
await quit();
await launch({ FERRY_HOST: `127.0.0.1:${port}` });

// The camera turns up: the gallery fills with thumbnails.
const camera = spawn("python", ["-I", join(root, "scripts", "mock-cameras", "server.py"), "ricoh", String(port), card], {
  env: { ...process.env, MOCK_THUMBS: "1", MOCK_DELAY: "1.5" },
  stdio: "inherit",
});
children.push(camera);
await until(`document.querySelectorAll('#gallery img').length >= ${photos.length}`, "the gallery with thumbnails", 120);
// Bigger thumbnails than the default, so the gallery fills the window.
await run("(() => { const s = document.getElementById('thumb-size'); s.value = '230'; s.dispatchEvent(new Event('input')); })()");
await sleep(2000);

// 4. Settings, with the Pictures folder chosen.
await run("document.getElementById('settings-button').click()");
await run("document.getElementById('preset-pictures').click()");
await until("document.getElementById('folder').value.length > 0", "the import folder");
await run("document.activeElement.blur()");
await sleep(1000);
await shot("4-settings");
await run("document.querySelector('#settings button[value=close]').click()");
await until("!document.getElementById('settings').open", "Settings to close");

// 2. The gallery after importing the first day, with a few more photos selected.
await run("[...document.querySelectorAll('#gallery .cell')].slice(0, 6).forEach((c) => c.click())");
await run("document.getElementById('import-selected').click()");
await until("document.querySelectorAll('#gallery .cell.imported').length >= 6 && !document.getElementById('import-new').hidden", "the first import", 120);
await run("[...document.querySelectorAll('#gallery .cell')].slice(7, 10).forEach((c) => c.click())");
await sleep(2000);
await shot("2-gallery");

// 3. An import in progress.
await run("document.querySelectorAll('#gallery .cell.selected').forEach((c) => c.click())");
await run("document.getElementById('import-new').click()");
await until("!document.getElementById('progress').hidden && /\\b[5-8] of \\d+/.test(document.getElementById('status').textContent)", "import progress", 120);
await shot("3-import");

console.log(`screenshots in ${out}: ${shots.join(", ")}`);
process.exit(0);

async function launch(env) {
  ferry = spawn(exe, [], {
    env: { ...process.env, ...env, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${devtools}` },
    stdio: "ignore",
  });
  children.push(ferry);
  const pid = ferry.pid;
  ferry.on("exit", (code) => console.log(`Ferry ${pid} exited (${code})`));
  console.log(`started ${exe} (pid ${pid})`);
  page = await connect();
}

// Ends Ferry with its sidecar and WebView2 processes, so the next start gets the DevTools port again.
async function quit() {
  spawnSync("taskkill", ["/PID", String(ferry.pid), "/T", "/F"], { stdio: "inherit" });
  spawnSync("taskkill", ["/IM", "ferryctl.exe", "/F"], { stdio: "ignore" });
  for (let i = 0; i < 30; i++) {
    try { await fetch(`http://127.0.0.1:${devtools}/json`); } catch { return; }
    await sleep(1000);
  }
  throw new Error("Ferry's DevTools port stayed open after quitting");
}

async function shot(name) {
  const file = join(out, `${name}.png`);
  const capture = spawnSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", join(import.meta.dirname, "capture-window.ps1"),
    "-ProcessId", String(ferry.pid), "-Out", file], { stdio: "inherit" });
  if (capture.status !== 0) throw new Error(`capturing ${name} failed`);
  shots.push(`${name}.png`);
}

// The DevTools protocol over the page's WebSocket (Node's built-in WebSocket).
async function connect() {
  for (let i = 0; i < 120; i++) {
    try {
      const pages = await (await fetch(`http://127.0.0.1:${devtools}/json`)).json();
      const target = pages.find((p) => p.type === "page" && p.url.startsWith("http"));
      if (target) {
        const socket = new WebSocket(target.webSocketDebuggerUrl);
        await new Promise((ok, fail) => ((socket.onopen = ok), (socket.onerror = fail)));
        let id = 0;
        const pending = new Map();
        socket.onmessage = (m) => {
          const message = JSON.parse(m.data);
          pending.get(message.id)?.(message);
          pending.delete(message.id);
        };
        return (method, params) => new Promise((ok) => {
          pending.set(++id, ok);
          socket.send(JSON.stringify({ id, method, params }));
        });
      }
    } catch {}
    await sleep(1000);
  }
  throw new Error("the app's WebView2 didn't open its DevTools port");
}

async function run(expression) {
  const reply = await page("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (reply.result?.exceptionDetails) throw new Error(`${expression}: ${reply.result.exceptionDetails.exception?.description}`);
  return reply.result?.result?.value;
}

async function until(expression, what, seconds = 60) {
  for (let i = 0; i < seconds * 2; i++) {
    // The page may still be loading: an exception counts as "not yet".
    if (await run(`(() => { try { return !!(${expression}); } catch { return false; } })()`)) return;
    await sleep(500);
  }
  await shot(`failed-${what.replace(/\W+/g, "-")}`).catch(() => {});
  throw new Error(`timed out waiting for ${what}`);
}

function sleep(ms) {
  return new Promise((ok) => setTimeout(ok, ms));
}
