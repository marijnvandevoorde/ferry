// Packs the Windows build into an MSIX for the Microsoft Store (docs/microsoft-store.md).
//   pnpm run sidecar && pnpm tauri build --no-bundle && node scripts/build-msix.mjs
// The package identity comes from Partner Center (Product identity), through these environment variables:
//   MSIX_IDENTITY_NAME            Package/Identity/Name, e.g. 12345SmallVictories.Ferry
//   MSIX_PUBLISHER                Package/Identity/Publisher, e.g. CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX
//   MSIX_PUBLISHER_DISPLAY_NAME   Package/Properties/PublisherDisplayName
//   MSIX_DISPLAY_NAME             the reserved app name, e.g. Ferry
// The package is unsigned: the Store signs it. --stage-only writes the folder and manifest without packing
// (works on any OS, to check the layout). The .msix lands in src-tauri/target/msix.
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const app = join(import.meta.dirname, "..");
const tauri = join(app, "src-tauri");
const release = process.env.MSIX_RELEASE_DIR ?? join(tauri, "target", "release");
const out = join(tauri, "target", "msix");
const stage = join(out, "package");
const stageOnly = process.argv.includes("--stage-only");

const identity = {
  IDENTITY_NAME: required("MSIX_IDENTITY_NAME", /^[A-Za-z0-9.-]{3,50}$/, "3 to 50 letters, digits, dots or dashes"),
  PUBLISHER: required("MSIX_PUBLISHER", /^CN=.+/, "starts with CN="),
  PUBLISHER_DISPLAY_NAME: required("MSIX_PUBLISHER_DISPLAY_NAME", /\S/, "not empty"),
  DISPLAY_NAME: required("MSIX_DISPLAY_NAME", /\S/, "not empty"),
};
// The Store wants four numbers with the last one 0: 0.3.4 -> 0.3.4.0.
const version = JSON.parse(readFileSync(join(tauri, "tauri.conf.json"), "utf8")).version;
if (!/^\d+\.\d+\.\d+$/.test(version)) throw new Error(`tauri.conf.json version ${version} isn't x.y.z`);
const values = { ...identity, VERSION: `${version}.0` };

rmSync(out, { recursive: true, force: true });
mkdirSync(join(stage, "Assets"), { recursive: true });

// What the MSI installs (tauri.conf.json, tauri.windows.conf.json): the app, the ferryctl sidecar next to it,
// the Swift and Visual C++ runtime DLLs ferryctl needs, and the license notices.
copy(join(release, "ferry.exe"), "Ferry.exe");
copy(join(release, "ferryctl.exe"), "ferryctl.exe");
const runtime = join(tauri, "binaries", "windows-runtime");
if (!existsSync(runtime)) throw new Error(`${runtime} is missing: run pnpm run sidecar on Windows first`);
for (const dll of readdirSync(runtime).filter((f) => f.toLowerCase().endsWith(".dll"))) copy(join(runtime, dll), dll);
copy(join(tauri, "THIRD-PARTY-NOTICES.txt"), "THIRD-PARTY-NOTICES.txt");
// Microsoft's WebView2 bootstrapper (the link Tauri's installers use): an MSIX can't install the runtime, so the
// app runs this on first start when Windows lacks it (src-tauri/src/webview2.rs). msix.yml checks its signature.
const bootstrapper = await fetch("https://go.microsoft.com/fwlink/p/?LinkId=2124703");
if (!bootstrapper.ok) throw new Error(`downloading the WebView2 bootstrapper failed: HTTP ${bootstrapper.status}`);
writeFileSync(join(stage, "MicrosoftEdgeWebview2Setup.exe"), Buffer.from(await bootstrapper.arrayBuffer()));
for (const logo of readdirSync(join(app, "msix", "Assets"))) copy(join(app, "msix", "Assets", logo), join("Assets", logo));

let manifest = readFileSync(join(app, "msix", "AppxManifest.xml"), "utf8");
manifest = manifest.replace(/\{\{(\w+)\}\}/g, (_, key) => {
  if (!(key in values)) throw new Error(`AppxManifest.xml names an unknown value {{${key}}}`);
  return xml(values[key]);
});
writeFileSync(join(stage, "AppxManifest.xml"), manifest);
console.log(`staged ${readdirSync(stage).length} entries in ${stage} (version ${values.VERSION})`);
if (stageOnly) process.exit(0);

const msix = join(out, `Ferry_${version}_x64.msix`);
execFileSync(makeappx(), ["pack", "/d", stage, "/p", msix, "/o"], { stdio: "inherit" });
console.log(`packed ${msix}`);

function required(name, pattern, rule) {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`${name} isn't set: copy it from Partner Center > Product identity (docs/microsoft-store.md)`);
  if (!pattern.test(value)) throw new Error(`${name} "${value}" doesn't look right: ${rule}`);
  return value;
}

function copy(from, to) {
  if (!existsSync(from)) throw new Error(`${from} is missing: build the app first (pnpm tauri build --no-bundle)`);
  copyFileSync(from, join(stage, to));
}

function xml(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

// MakeAppx.exe from the newest Windows SDK.
function makeappx() {
  const kits = join(process.env["ProgramFiles(x86)"] ?? "C:\\Program Files (x86)", "Windows Kits", "10", "bin");
  const versions = existsSync(kits) ? readdirSync(kits).filter((d) => /^10\./.test(d)) : [];
  versions.sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
  for (const v of versions) {
    const exe = join(kits, v, "x64", "makeappx.exe");
    if (existsSync(exe)) return exe;
  }
  throw new Error(`no makeappx.exe under ${kits}: install the Windows SDK`);
}
