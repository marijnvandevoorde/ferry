#!/usr/bin/env python3
"""App Store Connect chores for the Mac app, over the App Store Connect API.

    scripts/app-store.py setup          everything below in order, asking before each step
    scripts/app-store.py status         what the listing still needs before review
    scripts/app-store.py contact        set the App Review contact (asks for name, phone, email)
    scripts/app-store.py screenshots [folder]   take the screenshots against the camera emulator, its card filled
                                               with the JPEGs in folder, and upload them
    scripts/app-store.py developer-id   create the Developer ID certificate and store it as GitHub secrets
    scripts/app-store.py upload-build   turn on App Store uploads and rerun the Mac job of the latest release
    scripts/app-store.py notes          set the App Review notes from docs/app-review-notes.txt (submit does this too)
    scripts/app-store.py submit         start the next version if the last one is live, attach the newest build,
                                        set What's New from docs/app-store-whats-new.txt and submit it for review
    scripts/app-store.py revoke-dev-certs SERIAL...   revoke the Apple Development certificates with these serial
                                               numbers (the release job's, made by automatic signing on each run)

Reads the API key from ~/.appstoreconnect/config.json ({"keyId", "issuerId", "privateKey": path to the .p8}),
or from ASC_CONFIG. Needs Python's cryptography package; developer-id and upload-build also need gh.
"""
import base64
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = "marijnvandevoorde/ferry"
BUNDLE_ID = "io.github.fujiimport.FujiImport"
PREFS = pathlib.Path.home() / "Library/Containers/io.github.fujiimport.FujiImport/Data/Library/Preferences/io.github.fujiimport.FujiImport"
HISTORY = pathlib.Path.home() / "Library/Containers/io.github.fujiimport.FujiImport/Data/Library/Application Support/FujiImport/imported.json"
SCENES = [
    "the gallery, with the emulated camera's photos listed",
    "the gallery with a few photos selected (don't import)",
    "Settings",
    "the connect screen (the script stops the emulator first, so wait until Ferry shows it)",
]

CONFIG = json.loads(pathlib.Path(os.environ.get("ASC_CONFIG", "~/.appstoreconnect/config.json")).expanduser().read_text())


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def token():
    key = serialization.load_pem_private_key(pathlib.Path(CONFIG["privateKey"]).expanduser().read_bytes(), None)
    now = int(time.time())
    header = b64(json.dumps({"alg": "ES256", "kid": CONFIG["keyId"], "typ": "JWT"}).encode())
    claims = b64(json.dumps({"iss": CONFIG["issuerId"], "iat": now, "exp": now + 900, "aud": "appstoreconnect-v1"}).encode())
    r, s = utils.decode_dss_signature(key.sign(header + b"." + claims, ec.ECDSA(hashes.SHA256())))
    return (header + b"." + claims + b"." + b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))).decode()


def api(path, method="GET", body=None, fail=True):
    url = path if path.startswith("https:") else f"https://api.appstoreconnect.apple.com/v1/{path}"
    request = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None,
                                     headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        message = f"{method} {path}: {error.code}\n{error.read().decode()[:1000]}"
        if fail:
            sys.exit(message)
        print(message)
        return None


def app_id():
    return api(f"apps?filter[bundleId]={BUNDLE_ID}")["data"][0]["id"]


def editable_version(create=False):
    query = (f"apps/{app_id()}/appStoreVersions?filter[platform]=MAC_OS"
             "&filter[appStoreState]=PREPARE_FOR_SUBMISSION,DEVELOPER_REJECTED,REJECTED,METADATA_REJECTED,READY_FOR_REVIEW"
             "&include=appStoreReviewDetail,build,appStoreVersionLocalizations")
    versions = api(query)
    if not versions["data"] and create:
        # The previous version went live: start the next one. Apple copies the listing from the live version.
        number = project_version()
        api("appStoreVersions", "POST", {"data": {"type": "appStoreVersions",
                                                  "attributes": {"platform": "MAC_OS", "versionString": number},
                                                  "relationships": {"app": {"data": {"type": "apps", "id": app_id()}}}}})
        print(f"created App Store version {number}")
        versions = api(query)
    if not versions["data"]:
        sys.exit("no version to edit: run submit, or create one in App Store Connect")
    return versions["data"][0], versions.get("included", [])


def ask(question):
    return input(f"{question}: ").strip()


def status():
    version, included = editable_version()
    attrs = version["attributes"]
    print(f"Version {attrs['versionString']} ({attrs['appStoreState']})")
    review = next((i for i in included if i["type"] == "appStoreReviewDetails"), None)
    locale = next(i for i in included if i["type"] == "appStoreVersionLocalizations")
    sets = api(f"appStoreVersionLocalizations/{locale['id']}/appScreenshotSets?include=appScreenshots")
    shots = len([i for i in sets.get("included", []) if i["type"] == "appScreenshots"])
    info = api(f"apps/{app_id()}/appInfos?include=appInfoLocalizations")
    privacy = next(i for i in info["included"] if i["type"] == "appInfoLocalizations")["attributes"]["privacyPolicyUrl"]
    builds = api(f"builds?filter[app]={app_id()}&filter[preReleaseVersion.version]={attrs['versionString']}&limit=1")
    no_build = "none uploaded yet: run upload-build"
    if not builds["data"]:
        # An upload Apple rejected never becomes a build; its reason is only on the upload.
        uploads = api(f"apps/{app_id()}/buildUploads", fail=False).get("data", [])
        failed = [u for u in uploads if u["attributes"]["cfBundleShortVersionString"] == attrs["versionString"]
                  and u["attributes"]["state"]["state"] == "FAILED"]
        if failed:
            errors = failed[0]["attributes"]["state"]["errors"]
            no_build = "upload rejected: " + "; ".join(f"{e['code']} {e['description']}" for e in errors)
    checks = [
        ("Build attached", bool(version["relationships"]["build"]["data"]),
         "uploaded, run submit" if builds["data"] else no_build),
        ("Screenshots", shots > 0, "run screenshots"),
        ("App Review contact", bool(review and review["attributes"]["contactEmail"]), "run contact"),
        ("Description", bool(locale["attributes"]["description"]), "fill in App Store Connect"),
        ("Privacy policy URL", bool(privacy), "fill in App Store Connect"),
    ]
    for name, ok, fix in checks:
        print(f"  {'ok ' if ok else 'TODO'} {name}" + ("" if ok else f": {fix}"))
    print("  ?    App Privacy (not in the API): App Store Connect → App Privacy → Data Not Collected → Publish")


def contact():
    review_detail({"contactFirstName": ask("First name"), "contactLastName": ask("Last name"),
                   "contactPhone": ask("Phone, with country code (+32 ...)"), "contactEmail": ask("Email")})
    print("App Review contact set")


def review_detail(attrs):
    version, included = editable_version()
    review = next((i for i in included if i["type"] == "appStoreReviewDetails"), None)
    if review:
        api(f"appStoreReviewDetails/{review['id']}", "PATCH",
            {"data": {"type": "appStoreReviewDetails", "id": review["id"], "attributes": attrs}})
    else:
        api("appStoreReviewDetails", "POST", {"data": {"type": "appStoreReviewDetails", "attributes": attrs, "relationships": {
            "appStoreVersion": {"data": {"type": "appStoreVersions", "id": version["id"]}}}}})


def notes():
    review_detail({"notes": (ROOT / "docs/app-review-notes.txt").read_text().strip()})
    print("App Review notes set from docs/app-review-notes.txt")


def whats_new(included):
    """Sets "What's New in This Version" (required for every version after the first) from docs/app-store-whats-new.txt."""
    text = (ROOT / "docs/app-store-whats-new.txt").read_text().strip()
    for locale in (i for i in included if i["type"] == "appStoreVersionLocalizations"):
        api(f"appStoreVersionLocalizations/{locale['id']}", "PATCH", {"data": {
            "type": "appStoreVersionLocalizations", "id": locale["id"], "attributes": {"whatsNew": text}}})
    print("What's New set from docs/app-store-whats-new.txt")


def defaults(*args):
    return subprocess.run(["defaults", *args], capture_output=True, text=True).stdout.strip()


def start_emulator(photos, out):
    """Starts the Fujifilm emulator (scripts/vcam) with a fresh card holding the JPEGs in `photos`."""
    jpegs = sorted(f for f in pathlib.Path(photos).expanduser().iterdir() if f.suffix.lower() in (".jpg", ".jpeg"))[:30]
    if not jpegs:
        sys.exit(f"no JPEGs in {photos}")
    card = out / "card/DCIM/100_FUJI"
    card.mkdir(parents=True)
    for number, jpeg in enumerate(jpegs, 1):
        shutil.copy(jpeg, card / f"DSCF{number:04}.JPG")
    subprocess.run(["docker", "rm", "-f", "fujikit-vcam"], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--name", "fujikit-vcam", "-p", "55740-55742:55740-55742",
                    "-v", f"{out / 'card'}:/card", os.environ.get("VCAM_IMAGE", "vcam-fuji"),
                    "stdbuf", "-oL", "build/vcam", "fuji_x_t20", "tcp", "--local-ip", "--fs", "/card"],
                   capture_output=True, check=True)
    print(f"the emulated X-T20 has {len(jpegs)} photos from {photos}")


def screenshots(photos=None):
    photos = photos or ask("Folder with the JPEGs to show on the emulated camera")
    out = pathlib.Path(tempfile.mkdtemp(prefix="ferry-screenshots-"))
    host, frame_key = defaults("read", str(PREFS), "cameraHost"), "NSWindow Frame main-AppWindow-1"
    frame = defaults("read", str(PREFS), frame_key)
    history = HISTORY.read_bytes() if HISTORY.exists() else None
    print("Building Ferry and starting the camera emulator…")
    subprocess.run(["xcodebuild", "-quiet", "-project", "Ferry.xcodeproj", "-scheme", "Ferry", "-configuration", "Debug",
                    "-derivedDataPath", ".build/xcode", "build"], cwd=ROOT, check=True)
    start_emulator(photos, out)
    subprocess.run(["osascript", "-e", 'quit app "Ferry"'], capture_output=True)
    defaults("write", str(PREFS), "cameraHost", "127.0.0.1")
    defaults("write", str(PREFS), frame_key, "100 100 1280 800 0 0 1800 1130 ")
    subprocess.run(["open", ROOT / ".build/xcode/Build/Products/Debug/Ferry.app"])
    try:
        files = []
        for number, scene in enumerate(SCENES, 1):
            if number == len(SCENES):
                subprocess.run(["docker", "stop", "fujikit-vcam"], capture_output=True)
            input(f"\n{number}/{len(SCENES)}: show {scene}, then press Enter and click the Ferry window.")
            raw = out / f"raw-{number}.png"
            subprocess.run(["screencapture", "-W", "-o", "-x", raw], check=True)
            if not raw.exists():
                print("no capture, skipped")
                continue
            files.append(fit(raw, out / f"ferry-{number}.png"))
    finally:
        subprocess.run(["osascript", "-e", 'quit app "Ferry"'], capture_output=True)
        defaults("write", str(PREFS), "cameraHost", host)
        if frame:
            defaults("write", str(PREFS), frame_key, frame)
        if history is not None:
            HISTORY.write_bytes(history)
        subprocess.run(["docker", "rm", "-f", "fujikit-vcam"], capture_output=True)
        print(f"\nRestored Ferry's settings and import history, removed the emulator. Screenshots: {out}")
    if files and ask("Upload them to App Store Connect, replacing the current ones? [y/N]").lower() == "y":
        upload(files)


def fit(raw, path):
    """Scales a window capture into a 2560×1600 canvas, the size the Mac App Store asks for."""
    size = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", raw], capture_output=True, text=True).stdout
    width, height = (int(line.split()[-1]) for line in size.strip().split("\n")[1:])
    scale = min(2400 / width, 1480 / height)
    subprocess.run(["sips", "-z", str(round(height * scale)), str(round(width * scale)), raw, "--out", path], capture_output=True, check=True)
    subprocess.run(["sips", "-p", "1600", "2560", "--padColor", "E9EDF2", path], capture_output=True, check=True)
    return path


def upload(files):
    _, included = editable_version()
    locale = next(i for i in included if i["type"] == "appStoreVersionLocalizations")
    sets = api(f"appStoreVersionLocalizations/{locale['id']}/appScreenshotSets?include=appScreenshots")
    desktop = next((s for s in sets["data"] if s["attributes"]["screenshotDisplayType"] == "APP_DESKTOP"), None)
    if desktop:
        for shot in desktop["relationships"]["appScreenshots"]["data"] or []:
            api(f"appScreenshots/{shot['id']}", "DELETE")
    else:
        desktop = api("appScreenshotSets", "POST", {"data": {"type": "appScreenshotSets", "attributes": {
            "screenshotDisplayType": "APP_DESKTOP"}, "relationships": {"appStoreVersionLocalization": {
                "data": {"type": "appStoreVersionLocalizations", "id": locale["id"]}}}}})["data"]
    for file in files:
        data = pathlib.Path(file).read_bytes()
        shot = api("appScreenshots", "POST", {"data": {"type": "appScreenshots", "attributes": {
            "fileName": pathlib.Path(file).name, "fileSize": len(data)}, "relationships": {"appScreenshotSet": {
                "data": {"type": "appScreenshotSets", "id": desktop["id"]}}}}})["data"]
        for part in shot["attributes"]["uploadOperations"]:
            headers = {h["name"]: h["value"] for h in part["requestHeaders"]}
            chunk = data[part["offset"]:part["offset"] + part["length"]]
            urllib.request.urlopen(urllib.request.Request(part["url"], data=chunk, method=part["method"], headers=headers))
        api(f"appScreenshots/{shot['id']}", "PATCH", {"data": {"type": "appScreenshots", "id": shot["id"], "attributes": {
            "uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
        print(f"uploaded {pathlib.Path(file).name}")


def developer_id():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        subprocess.run(["/usr/bin/openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", tmp / "key.pem",
                        "-out", tmp / "req.csr", "-subj", "/CN=Ferry Developer ID"], check=True, capture_output=True)
        csr = (tmp / "req.csr").read_text()
        for kind in ["DEVELOPER_ID_APPLICATION_G2", "DEVELOPER_ID_APPLICATION"]:
            created = api("certificates", "POST", {"data": {"type": "certificates", "attributes": {
                "certificateType": kind, "csrContent": csr}}}, fail=False)
            if created:
                break
        else:
            sys.exit("Apple refused: only the Account Holder can create it, at developer.apple.com → "
                     "Certificates → + → Developer ID Application (docs/releasing.md)")
        cert = created["data"]
        print(f"created {cert['attributes']['name']}, valid until {cert['attributes']['expirationDate'][:10]}")
        (tmp / "cert.der").write_bytes(base64.b64decode(cert["attributes"]["certificateContent"]))
        subprocess.run(["/usr/bin/openssl", "x509", "-inform", "der", "-in", tmp / "cert.der", "-out", tmp / "cert.pem"], check=True)
        password = secrets.token_urlsafe(24)
        subprocess.run(["/usr/bin/openssl", "pkcs12", "-export", "-inkey", tmp / "key.pem", "-in", tmp / "cert.pem",
                        "-out", tmp / "id.p12", "-passout", "env:P12_PASSWORD"], check=True, env=os.environ | {"P12_PASSWORD": password})
        for name, value in [("DEVELOPER_ID_P12", base64.b64encode((tmp / "id.p12").read_bytes()).decode()),
                            ("DEVELOPER_ID_P12_PASSWORD", password)]:
            subprocess.run(["gh", "secret", "set", name, "-R", REPO], input=value, text=True, check=True)
    print("stored DEVELOPER_ID_P12 and DEVELOPER_ID_P12_PASSWORD; the next release builds the DMG")


def upload_build():
    subprocess.run(["gh", "variable", "set", "APP_STORE_UPLOAD", "-R", REPO, "--body", "true"], check=True)
    # release.py starts the release on its tag by hand; runs on a branch are dry runs, which upload nothing.
    runs = json.loads(subprocess.run(["gh", "run", "list", "-R", REPO, "--workflow", "release.yml", "--event",
                                      "workflow_dispatch", "--limit", "50", "--json", "databaseId,headBranch"],
                                     capture_output=True, text=True, check=True).stdout)
    run = next((r for r in runs if re.fullmatch(r"v\d+\.\d+\.\d+", r["headBranch"])), None)
    if not run:
        sys.exit("no release run on a tag: release with scripts/release.py first")
    jobs = json.loads(subprocess.run(["gh", "run", "view", str(run["databaseId"]), "-R", REPO, "--json", "jobs"],
                                     capture_output=True, text=True, check=True).stdout)["jobs"]
    mac = next(job for job in jobs if job["name"] == "mac")
    subprocess.run(["gh", "run", "rerun", str(run["databaseId"]), "-R", REPO, "--job", str(mac["databaseId"])], check=True)
    print(f"rerunning the Mac job of {run['headBranch']}: it uploads the build to App Store Connect; "
          "Apple then processes it for 10 to 30 minutes")


def project_version():
    return re.search(r'MARKETING_VERSION: "([^"]+)"', (ROOT / "project.yml").read_text()).group(1)


def match_project_version(version):
    """Renames the unsubmitted App Store version to the app's version in project.yml (the newest release)."""
    number = project_version()
    if version["attributes"]["versionString"] != number:
        api(f"appStoreVersions/{version['id']}", "PATCH",
            {"data": {"type": "appStoreVersions", "id": version["id"], "attributes": {"versionString": number}}})
        print(f"renamed App Store version {version['attributes']['versionString']} to {number}")
        version["attributes"]["versionString"] = number
    return number


def submit():
    version, included = editable_version(create=True)
    number = match_project_version(version)
    builds = api(f"builds?filter[app]={app_id()}&filter[preReleaseVersion.version]={number}"
                 "&filter[processingState]=VALID&sort=-uploadedDate&limit=1")["data"]
    if not builds:
        sys.exit(f"no processed build of {number} yet: run upload-build, then wait for Apple's email")
    build = builds[0]
    api(f"appStoreVersions/{version['id']}/relationships/build", "PATCH", {"data": {"type": "builds", "id": build["id"]}})
    print(f"attached build {build['attributes']['version']} to {number}")
    notes()
    if len(api(f"apps/{app_id()}/appStoreVersions?filter[platform]=MAC_OS&limit=2")["data"]) > 1:  # not the first release
        whats_new(included)
    status()
    if ask(f"Submit Ferry {number} for App Review? [y/N]").lower() != "y":
        return
    # After a rejection the version stays in the old submission ("Unresolved issues"); resubmit that one.
    unresolved = api(f"apps/{app_id()}/reviewSubmissions?filter[platform]=MAC_OS&filter[state]=UNRESOLVED_ISSUES")["data"]
    if unresolved:
        submission = unresolved[0]
    else:
        submission = api("reviewSubmissions", "POST", {"data": {"type": "reviewSubmissions", "attributes": {"platform": "MAC_OS"},
                         "relationships": {"app": {"data": {"type": "apps", "id": app_id()}}}}})["data"]
        api("reviewSubmissionItems", "POST", {"data": {"type": "reviewSubmissionItems", "relationships": {
            "reviewSubmission": {"data": {"type": "reviewSubmissions", "id": submission["id"]}},
            "appStoreVersion": {"data": {"type": "appStoreVersions", "id": version["id"]}}}}})
    api(f"reviewSubmissions/{submission['id']}", "PATCH", {"data": {"type": "reviewSubmissions", "id": submission["id"],
                                                                     "attributes": {"submitted": True}}})
    print("submitted for review")


def revoke_dev_certs(*serials):
    """Revokes Apple Development certificates by serial number. Automatic signing makes one on every CI run, and
    Apple caps how many an account may have; the runner's key dies with it, so the release job revokes its own."""
    wanted = {serial.upper().lstrip("0") for serial in serials}
    certificates = api("certificates?limit=200&filter[certificateType]=DEVELOPMENT&fields[certificates]=serialNumber")["data"]
    for certificate in certificates:
        if certificate["attributes"]["serialNumber"].upper().lstrip("0") in wanted:
            api(f"certificates/{certificate['id']}", "DELETE")
            print(f"revoked development certificate {certificate['id']}")


def setup():
    for name, step in [("Create the Developer ID certificate", developer_id), ("Upload the build", upload_build),
                       ("Set the App Review contact", contact), ("Take and upload the screenshots", screenshots)]:
        if ask(f"\n{name}? [Y/n]").lower() in ("", "y"):
            try:
                step()
            except SystemExit as stop:
                print(f"{name} failed: {stop}")
    print("\nIn App Store Connect → App Privacy, choose Data Not Collected and Publish. Then, once Apple emails that "
          "the build is processed: scripts/app-store.py submit\n")
    status()


COMMANDS = {"setup": setup, "status": status, "contact": contact, "screenshots": screenshots, "developer-id": developer_id,
            "upload-build": upload_build, "notes": notes, "submit": submit, "revoke-dev-certs": revoke_dev_certs}

if __name__ == "__main__":
    variadic = len(sys.argv) > 1 and sys.argv[1] == "revoke-dev-certs"
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS or (not variadic and len(sys.argv) > (3 if sys.argv[1] == "screenshots" else 2)):
        sys.exit(__doc__)
    os.chdir(ROOT)
    COMMANDS[sys.argv[1]](*sys.argv[2:])
