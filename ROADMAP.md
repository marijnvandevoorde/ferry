# Roadmap

**Goal:** get photos off a camera without cables or card readers, into whatever the user already uses.
Not a Lightroom replacement: no editing, no catalog, no ratings, no remote shooting.
See the [round table](docs/roundtable.md) for the reasoning.

Each step is a small GitHub issue, grouped into [milestones](https://github.com/marijnvandevoorde/ferry/milestones).
The order below is the order of work.

## ✅ v0.1: X-T20 to Apple Photos

- Fuji Wi-Fi protocol (PTP over TCP) in Swift
- Mac app: auto-detect, gallery, import new or selected photos to Apple Photos, remember what was imported
- Works with a VPN on (binds to the Wi-Fi interface)

## ✅ v0.2: All Fuji Wi-Fi cameras

Fuji cameras from roughly 2014 to 2021 that work with *Camera Remote* over Wi-Fi.

- Detect the camera's protocol generation from its version properties
- Cameras without remote mode (X-A2, X30, X-E2 era)
- "Send selected images" started from the camera (multiple-transfer mode)
- Test every model the vcam emulator knows: X-A2, X30, X-F10, X-T2, X-T4, X-T30, X-S10, X-H1, GFX100 II
- Warn when the camera sends reduced-size JPEGs
- Camera-specific instructions in the app
- Compatibility table and a camera test report template
- CI: build and unit tests

## ✅ v0.3: Mac app polish

In the [Mac App Store](https://apps.apple.com/app/ferry-camera-photo-import/id6831189899) since 2026-12-01. 0.3.4 live since 2026-12-03. 0.3.5 (build 13) submitted 2026-12-21, goes live on approval.

- Destinations: Apple Photos, or a folder with a date template
- Hand-off to Lightroom Classic (auto-import folder) and Capture One (hot folder)
- Optional backup copy to a second folder
- Menu bar mode, notifications, launch at login
- Keep the Mac awake during an import, resume after a dropped connection
- Quick Look preview, skip videos, optional filename template
- Rejoin the previous Wi-Fi network after an import
- Sandboxed, so it can ship in the Mac App Store
- Signed and notarized DMG, Mac App Store submission, Homebrew cask

## ✅ v0.4: Import over home Wi-Fi

Fuji's *PC AutoSave* lets the camera join your home network and send photos to the computer. The Mac stays online.

- Register the computer with the camera
- Receive photos when the camera connects
- Pairing UI in the app

## ✅ v0.5: Portable core

- FerryKit builds on Linux and Windows
- `ferryctl import` and `ferryctl watch`: import new photos into a folder from the command line, or automatically when the camera appears
- CI on Linux and Windows, protocol tests against the emulator

## v1.0: Windows and Linux app

- ✅ Decide the GUI technology: Tauri with `ferryctl serve` as a sidecar ([ADR 0001](docs/adr/0001-windows-linux-app.md))
- Windows and Linux app: connect, gallery, import. Built in `apps/desktop`. Waiting for a run of the release installers
  on real Windows and Linux machines (#36, #37, #41)
- ✅ Destinations: Pictures folder (Windows Photos), Lightroom Classic, Photoshop Elements watched folders,
  digiKam, darktable, Shotwell, Immich
- Tray icon, start at login: built, waiting for the same real-machine run (#41)
- ✅ GPG-signed AppImage and .deb
- Microsoft Store (#42): "Ferry – Camera Wi-Fi Import" (9NL63Q1KFCCC) live since 2026-12-11, 0.3.5 with the WebView2
  bootstrapper (#94) live by 2026-12-21. Build and checklist: [docs/microsoft-store.md](docs/microsoft-store.md). Open:
  start at login in the packaged app uses the StartupTask API (#92), untested on Windows. Test the WebView2 install
  in Windows Sandbox

## Later: newer Fuji cameras

Cameras from about 2022 onwards (X-T5, X-S20, X100VI, …) pair over Bluetooth and then switch to Wi-Fi.

- Research the Bluetooth hand-off (needs testers with hardware)
- The newer gallery protocol
- Bluetooth pairing on macOS: built in b4bc964 (CoreBluetooth pairing, CoreWLAN join), needs a test on a real camera (#46)

## Later: other brands

Brands whose Wi-Fi transfer only works with a phone app.

- Camera driver abstraction
- Olympus / OM System, Ricoh GR, Sony (older "Send to Smartphone"), Panasonic Lumix, Canon and Nikon (PTP/IP), GoPro (Open GoPro)
- Canon and Nikon over PTP/IP: built and tested against an emulator, marked experimental in the app. Needs testers
  with a real camera (#52). Not covered: Canon's EOS Utility pairing, Nikon SnapBridge (Bluetooth) pairing

## Signing and stores

Every release is signed: Developer ID plus notarization and the App Store on macOS, a code-signing
certificate and the Microsoft Store on Windows, GPG-signed AppImage and .deb on Linux. Signing keys live in GitHub secrets,
never in the repository.

## Out of scope

Editing, catalogs, ratings and culling, remote shooting and liveview, deleting from the camera, accounts,
cloud, telemetry, firmware updates.
