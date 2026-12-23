# Microsoft Store

How the Windows app gets into the Microsoft Store (issue #42), and what goes into Partner Center.

## The route: MSIX

Tauri only builds MSI and NSIS installers. For those, the Store's "EXE or MSI app" route wants the installer
code-signed with a CA certificate, hosted by us, installable offline (WebView2 `offlineInstaller`) and silently.
We have no certificate, and direct downloads stay unsigned (decided 2026-11-05). So Ferry goes in as an
**MSIX**: the Store signs MSIX packages itself, and an unsigned one is fine to upload.

Tauri can't make an MSIX, so `apps/desktop/scripts/build-msix.mjs` does it with the Windows SDK's `makeappx`:
it takes the release build (`ferry.exe` as `Ferry.exe`), the `ferryctl.exe` sidecar with its Swift and
Visual C++ runtime DLLs, and the license notices (the same files the MSI installs), adds the logos in
`apps/desktop/msix/Assets`, Microsoft's WebView2 bootstrapper (below) and the manifest `apps/desktop/msix/AppxManifest.xml`, and packs
`src-tauri/target/msix/Ferry_<version>_x64.msix`.

What the manifest declares:

| What | Why |
|------|-----|
| `runFullTrust` (restricted) | A desktop app: it starts `ferryctl.exe` and runs `netsh` to join the camera's Wi-Fi |
| `internetClient`, `privateNetworkClientServer` | Cameras on the local network, an Immich server |
| `bluetooth` | The Bluetooth hand-off with newer Fujifilm cameras |
| Firewall rule for `ferryctl.exe`, TCP and UDP 51541–51542, every network type (public, private, domain) | PC AutoSave: the camera calls the computer; without it Windows asks the first time, and Windows often files a home network as public |
| Start-up task, off by default | Start at login (see below) |
| Windows 10 2004 (10.0.19041) or later, x64 | What Tauri supports |
| Languages en, de, es, fr, it, nl | The app's translations; Partner Center offers a listing for each |

The version is `tauri.conf.json`'s plus `.0` (0.3.4 → 0.3.4.0): the Store wants four numbers ending in 0.
The logos come from `brand/export.sh`.

**WebView2.** Windows 11 has the WebView2 runtime, but some Windows 10 PCs (and Windows Sandbox) don't. The MSI
and setup.exe install it while installing (Tauri's default `downloadBootstrapper`), but an MSIX can't run anything at
install time, and the manifest can't depend on it either (`win32dependencies:ExternalDependency` only works through
App Installer, not the Store). So the package carries Microsoft's bootstrapper, `MicrosoftEdgeWebview2Setup.exe`
(2 MB, downloaded by `build-msix.mjs`, signature checked in `msix.yml`), and the app runs it on start when the runtime
is missing (`src-tauri/src/webview2.rs`): Microsoft's installer window shows, downloads the runtime, and Ferry opens.

**Start at login.** The autostart plugin writes the Run registry key, which a packaged app can't use (Windows
keeps its registry writes private). The manifest declares a start-up task (`FerryStartup`) instead, and in the
packaged app the Settings switch drives it through the StartupTask API (`src-tauri/src/autostart.rs`). A launch at
login starts in the tray, like `--minimized` elsewhere. If the user turned Ferry off in Settings > Apps > Startup,
or a policy blocks it, only Windows can turn it back on: the switch stays off and says where. The MSI, setup.exe,
macOS and Linux keep the plugin.

## Package identity: repository variables

The package identity must match Partner Center exactly, or the upload fails. After reserving the name, open
Partner Center > Apps and games > Ferry > Product management > **Product identity** and copy:

| Partner Center | Repository variable | Looks like |
|----------------|---------------------|------------|
| Package/Identity/Name | `MSIX_IDENTITY_NAME` | `12345SmallVictories.Ferry` |
| Package/Identity/Publisher | `MSIX_PUBLISHER` | `CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX` |
| Package/Properties/PublisherDisplayName | `MSIX_PUBLISHER_DISPLAY_NAME` | the company's display name |
| The reserved app name | `MSIX_DISPLAY_NAME` | `Ferry` |

```sh
gh variable set MSIX_IDENTITY_NAME -R marijnvandevoorde/ferry --body '<Package/Identity/Name>'
gh variable set MSIX_PUBLISHER -R marijnvandevoorde/ferry --body '<Package/Identity/Publisher>'
gh variable set MSIX_PUBLISHER_DISPLAY_NAME -R marijnvandevoorde/ferry --body '<PublisherDisplayName>'
gh variable set MSIX_DISPLAY_NAME -R marijnvandevoorde/ferry --body 'Ferry'
```

These aren't secrets; nothing else is needed (no certificate).

## Building the MSIX

**On GitHub** (by hand, on a release tag; about half an hour):

```sh
gh workflow run msix.yml -R marijnvandevoorde/ferry --ref v0.3.4
```

The workflow builds the app, packs the MSIX, checks that the packaged `ferryctl.exe` starts without Swift
installed, keeps the `.msix` as the `msix` artifact (14 days), and installs a signed test copy on the runner to
prove the manifest is accepted. Download it with
`gh run download <run id> -R marijnvandevoorde/ferry -n msix`.

**By hand on a Windows PC** (if the hosted runner can't do it). Needs Windows 10/11 x64 with:

```powershell
winget install --id Git.Git
winget install --id Microsoft.VisualStudio.2022.BuildTools --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --add Microsoft.VisualStudio.Component.Windows11SDK.26100 --includeRecommended"
winget install --id Swift.Toolchain -e
winget install --id Rustlang.Rustup
winget install --id OpenJS.NodeJS
winget install --id Python.Python.3.13
npm install -g pnpm@12
```

Check that `swift --version` says 6.4.2, the version CI uses (`.github/workflows/msix.yml`); if winget
has a newer one, install 6.4.2 from swift.org instead. Then, in a new PowerShell:

```powershell
git clone https://github.com/marijnvandevoorde/ferry.git
cd ferry
git checkout v0.3.4
cd apps\desktop
pnpm install
pnpm run sidecar
pnpm tauri build --no-bundle
$env:MSIX_IDENTITY_NAME = "<Package/Identity/Name>"
$env:MSIX_PUBLISHER = "<Package/Identity/Publisher>"
$env:MSIX_PUBLISHER_DISPLAY_NAME = "<PublisherDisplayName>"
$env:MSIX_DISPLAY_NAME = "Ferry"
pnpm run msix
node scripts\check-sidecar.mjs src-tauri\target\msix\package
```

The package is `src-tauri\target\msix\Ferry_0.3.4_x64.msix`.

**Try it before uploading** (on the same PC). Turn on Settings > System > For developers > Developer Mode, then
register the unpacked folder, which needs no signing:

```powershell
Add-AppxPackage -Register src-tauri\target\msix\package\AppxManifest.xml
```

Start Ferry from the Start menu. Remove it with `Get-AppxPackage *Ferry* | Remove-AppxPackage`. Check:

- the app opens and finds a camera on its Wi-Fi; an import lands in the chosen folder;
- PC AutoSave: registering and receiving photos, with no firewall prompt;
- the Bluetooth hand-off and joining the camera's Wi-Fi (Windows 11 24H2 may ask for location access for Wi-Fi);
- notifications appear (Tauri's notification plugin is untested in a packaged app);
- start at login: the Settings switch turns on Ferry in Settings > Apps > Startup and back off; after a sign-in
  Ferry runs in the tray with its window hidden; turned off in Settings > Apps > Startup, the switch stays off and
  shows the hint;
- after removal, nothing of Ferry is left in Start or Settings > Apps.

**Without WebView2, in Windows Sandbox** (Windows 11 Pro; it has no WebView2 runtime). Copy the `.msix` from the
`msix` artifact into the Sandbox, rename it to `.zip` and extract it to the desktop as `package`, then in an
administrator PowerShell there:

```powershell
reg add HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock /v AllowDevelopmentWithoutDevLicense /t REG_DWORD /d 1 /f
Add-AppxPackage -Register C:\Users\WDAGUtilityAccount\Desktop\package\AppxManifest.xml
```

Start Ferry from the Start menu: Microsoft's "Installing Microsoft Edge WebView2 Runtime" window should appear, and
Ferry's window after it. Then check that Settings > Apps lists "Microsoft Edge WebView2 Runtime", and that it stays
after removing Ferry (it installed outside the package). Same check for the plain installers: run the MSI or
setup.exe in a fresh Sandbox; they install WebView2 themselves.

Optionally run the Windows App Certification Kit (part of the Windows SDK) on a signed copy, as the Store does.

## Submission checklist

Done by hand in Partner Center; CI only builds the package.

1. **Reserve the name**: Partner Center > Apps and games > New product > **MSIX or PWA app** > "Ferry"
   (if taken: "Ferry – Camera Wi-Fi Import", the Mac App Store fallback).
2. **Copy the identity** from Product identity into the four repository variables (above).
3. **Build the MSIX**: `gh workflow run msix.yml --ref v<version>` (or by hand), download the artifact.
4. **Start a submission** and fill in:
   - **Pricing and availability**: Free (as on the Mac). Markets: all markets. Visibility:
     public. No free trial, no sale.
   - **Properties**: category **Photo & video**; support info `https://github.com/marijnvandevoorde/ferry/issues`;
     website `https://ferry.small-victories.co`; privacy policy `https://ferry.small-victories.co/privacy/`.
     Product declarations: "can be installed on alternate drives" yes, the rest no.
     System requirements: Bluetooth recommended (only for newer Fujifilm cameras).
   - **Age ratings** (IARC questionnaire), category "Utility / productivity": no violence, fear, sexuality,
     gambling, language, drugs or crude humor; users can't interact with or share content with other users;
     no sharing of the user's location; no digital purchases; no unrestricted web access. Expected result:
     3+ / Everyone.
   - **Packages**: upload `Ferry_<version>_x64.msix`; device family Windows 10/11 Desktop only.
   - **Store listings**: English below; the other languages follow the site's translations (`site/i18n`).
   - **Submission options**: the justification for `runFullTrust` (below). Publishing: as soon as it passes.
5. **Submit**. Certification usually takes one to three days.
6. **Test on a real PC alongside the review** (#36): the Windows app has never run on real Windows hardware.
   Use the MSIX registration above, and keep an eye on #36 before the listing gets traffic (no announcements
   or links to the Store page until it passes).

For later versions: release as usual, run `msix.yml` on the new tag, and start a new submission with only the
package and "What's new" changed (`scripts/release.py` lists this under "left to do by hand").

## Listing (English)

**Name**: Ferry

**Short description** (shown first, up to 1,000 characters):

> Get the photos off your camera over Wi-Fi, straight into your Pictures folder or the app you already use.
> Ferry remembers what it imported, so next time you only get the new ones.

**Description**:

> Ferry copies the photos and videos on your camera to your PC over Wi-Fi. No cable, no card reader.
>
> Turn on the camera's Wi-Fi the way you would for its phone app, join its network, and Ferry finds the camera
> and shows what's on the card. Click Import New and only the photos you haven't imported yet are copied,
> checked and put where you want them.
>
> Tested in an emulator on Fujifilm and Canon models. Fujifilm, Canon, GoPro, Olympus / OM System, Ricoh,
> Sony and Panasonic cameras with Wi-Fi are supported; brands other than Fujifilm are experimental. The list
> of cameras is on the website.
>
> Free and open source (MIT). Ferry collects no data: it only talks to your camera and to where you import to.

**Product features** (up to 20, 200 characters each):

- Only new photos: Ferry remembers what it imported, even after you delete photos from your PC.
- Where you want them: your Pictures folder (Windows Photos), any folder, a folder Lightroom Classic or Photoshop Elements watches, or your own Immich server.
- Safe copies: every file is checked against what the camera reported.
- Pick on the camera: import only the photos you protected on the camera.
- Over your home Wi-Fi: Fujifilm cameras can send new photos with PC AutoSave, so your PC stays online.
- Stays out of the way: a tray icon, notifications, and an option to disconnect when the import is done.

**Search terms** (up to 7): camera, wifi, photo import, fujifilm, canon, transfer, wireless

**Copyright**: 2026 Marijn Vandevoorde

**Restricted capability justification** (`runFullTrust`):

> Ferry is a desktop app (Tauri/WebView2). It runs a helper process, ferryctl.exe, that talks to the camera
> over the local network, and runs netsh to join the camera's Wi-Fi network after the Bluetooth hand-off.

**Notes for certification**:

> Ferry imports photos from a camera's own Wi-Fi network, so a full test needs a Wi-Fi camera (Fujifilm X
> series, Canon EOS, GoPro and others). Without one, the app shows its connect screen with instructions. The
> app is open source; the camera emulator used for testing is described at
> https://github.com/marijnvandevoorde/ferry#building.

**Screenshots**: 1–10 PNGs of the Windows app, at least 1366×768. Take them on the GitHub runner:
`gh workflow run msix.yml -R marijnvandevoorde/ferry --ref main -f screenshots=true` (artifact
`windows-screenshots`; add `-f app_run=<run id>` to reuse an earlier run's build). It runs the real Windows app
against a mock Ricoh GR III with the CC0 photos in `scripts/screenshot-photos` and captures the window at
1920×1080: connect screen, gallery with imported photos marked, an import in progress, Settings.

**Store logos** (optional, recommended): a 1:1 app tile icon of 300×300:
`magick brand/icons/ferry-app-icon.png -resize 300x300 store-tile-300.png`.

## After the Store: winget and signed downloads

- Once Ferry is live, `winget install --source msstore <Store ID>` installs the Store version: no extra work.
- A winget-pkgs manifest for the direct MSI/setup.exe, and direct downloads without SmartScreen warnings, need
  a code-signing certificate. Options: **Azure Trusted Signing** (a monthly fee; check that Small Victories meets
  its organisation requirements, such as how long the company has existed) or an OV certificate on a hardware
  token or cloud HSM (yearly fee). Either way the key goes into GitHub secrets and `release.yml` signs the MSI
  and setup.exe. Out of scope for now.
