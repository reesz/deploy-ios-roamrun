#!/usr/bin/python3 -IB
"""Build once, deliver independently to selected, paired iOS devices."""
import argparse
import collections
import hashlib
import contextlib
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time
import uuid
import zipfile
from urllib.parse import urlparse


def roamrun_paths(home):
    """Keep the CLI and the GUI on the same build, even under launchd."""
    app = home / "Applications/RoamRun Handoff.app"
    binary = app / "Contents/MacOS/RoamRun"
    helper = app / "Contents/Resources/deploy-ios-bridge"
    if binary.is_file() and os.access(binary, os.X_OK) and helper.is_file():
        return str(app), str(binary)
    return "/Applications/RoamRun.app", "/opt/homebrew/bin/roamrun"


ROOT = Path.home() / "Library/Application Support/DeployIOS"
RR_APP, RR = roamrun_paths(Path.home())
TS = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
XCODE = "/usr/bin/xcodebuild"
XCRUN = "/usr/bin/xcrun"
BUNDLE = "io.github.mh-mobile.roamrun"
TTL = 24 * 3600
MAX_TRIES = 30
VERSION = "1.0.0"


class Problem(Exception):
    pass


def check(ok, message):
    if not ok:
        raise Problem(message)


def run(args, timeout=60, accept=(0,), **kw):
    try:
        p = sp.run([str(s) for s in args], capture_output=True, timeout=timeout,
                   text=True, errors="replace", **kw)
    except sp.TimeoutExpired:
        raise Problem(f"{Path(args[0]).name} timed out after {timeout}s")
    except OSError as exc:
        raise Problem(f"Could not run {args[0]} ({exc})")
    if p.returncode not in accept:
        lines = (p.stdout + "\n" + p.stderr).strip().splitlines()
        errors = [l for l in lines if "error:" in l.lower()]
        raise Problem("\n".join((errors or lines)[-10:])[-2400:] or f"{args[0]} exited {p.returncode}")
    return p


def read(path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text())


def store(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


@contextlib.contextmanager
def lock(worker=False):
    with (ROOT / "lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if worker:
                raise SystemExit(0)
            raise Problem("Another delivery is busy. Retry shortly.")
        yield


def inventory():
    rows = json.loads(run([RR, "devices", "--json"]).stdout)
    check(isinstance(rows, list), "Unexpected RoamRun inventory.")
    return rows


def find(rows, name):
    hits = [d for d in rows if name.casefold() in (d["name"].casefold(), d["id"].casefold())]
    check(len(hits) == 1, f"Unknown or ambiguous device {name!r}. Run deploy-ios devices.")
    return hits[0]


def selection(args, rows):
    groups = read(ROOT / "groups.json", {})
    ids = list(args.device)
    for name in args.group:
        check(name in groups, f"No such group {name!r}. Run deploy-ios groups.")
        ids.extend(groups[name])
    check(not (args.all and ids), "Use either --all or specific targets.")
    check(args.all or ids, "Choose --device NAME, --group NAME or --all.")
    chosen = rows if args.all else [find(rows, i) for i in ids]
    check(chosen, "No devices saved. Open RoamRun and use Add Device.")
    return list({d["id"]: d for d in chosen}.values())


def groups(cmd, argv):
    data = read(ROOT / "groups.json", {})
    rows = inventory()
    if cmd == "groups":
        check(not argv, "Usage: deploy-ios groups")
        for group, ids in data.items():
            items = [next((r["name"] for r in rows if r["id"] == i), "(removed)") for i in ids]
            print(group, "=", ", ".join(items))
        if not data:
            print("No groups saved. Use deploy-ios group NAME DEVICE [DEVICE ...]")
        return
    check(argv and re.fullmatch(r"[a-zA-Z0-9._-]{1,60}", argv[0]), "Provide a simple group name.")
    if cmd == "ungroup":
        check(len(argv) == 1 and argv[0] in data, "Usage: deploy-ios ungroup EXISTING_NAME")
        del data[argv[0]]
    else:
        check(len(argv) > 1, "Usage: deploy-ios group NAME DEVICE [DEVICE ...]")
        data[argv[0]] = list(dict.fromkeys(find(rows, d)["id"] for d in argv[1:]))
    store(ROOT / "groups.json", data)
    print("Saved groups.")


def choose_project(args):
    p = Path(args.project or args.workspace or args.source or ".").expanduser().resolve()
    check(p.exists(), f"Missing project at {p}")
    if p.suffix not in (".xcodeproj", ".xcworkspace"):
        choices = []
        for folder in (p, p / "ios"):
            for suffix in (".xcworkspace", ".xcodeproj"):
                choices = sorted(x for x in folder.glob("*" + suffix)
                                 if x.stem != "Pods" and not x.name.startswith("."))
                if choices:
                    break
            if choices:
                break
        check(len(choices) == 1, "Specify one --workspace or --project. Found "
              + (", ".join(x.name for x in choices) or "none."))
        p = choices[0]
    flag = "-workspace" if p.suffix == ".xcworkspace" else "-project"
    base = [XCODE, flag, str(p)]
    scheme = args.scheme
    if not scheme:
        result = json.loads(run(base + ["-list", "-json"], timeout=180, cwd=p.parent).stdout)
        schemes = result[flag[1:]].get("schemes", [])
        candidates = [s for s in schemes if not s.startswith("Pods-")]
        scheme = p.stem if p.stem in schemes else (candidates[0] if len(candidates) == 1 else None)
        check(scheme, "Specify --scheme. Available schemes: " + ", ".join(schemes))
    cmd = base + ["-scheme", scheme, "-configuration", args.configuration,
                  "-destination", "generic/platform=iOS"]
    if args.team:
        cmd.append("DEVELOPMENT_TEAM=" + args.team)
    if args.provision:
        cmd.append("-allowProvisioningUpdates")
    if args.xcconfig:
        cmd += ["-xcconfig", str(Path(args.xcconfig).expanduser().resolve(strict=True))]
    for setting in args.setting:
        check(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*=.*", setting), "Use --setting KEY=VALUE")
        cmd.append(setting)
    cmd += ["-derivedDataPath", str(ROOT / "DerivedData" / uuid.uuid5(
        uuid.NAMESPACE_URL, str(p) + "/" + scheme).hex)]
    print(f"{p.name} · {scheme} · {args.configuration} · iOS device")
    return p.parent, cmd, scheme


def build(project, args):
    folder, cmd, scheme = project
    settings = json.loads(run(cmd + ["-showBuildSettings", "-json"], timeout=240, cwd=folder).stdout)
    apps = []
    for row in settings:
        s = row["buildSettings"]
        if s.get("PRODUCT_TYPE") == "com.apple.product-type.application" and s.get("PLATFORM_NAME") == "iphoneos":
            if not args.target or row["target"] == args.target:
                apps.append((row["target"], Path(s["TARGET_BUILD_DIR"]) / s["FULL_PRODUCT_NAME"]))
    if len(apps) > 1 and not args.target:
        apps = [a for a in apps if a[0] == scheme] or apps
    check(len(apps) == 1, "Expected one iOS app. Select --target for a multi-app scheme. Candidates: "
          + ", ".join(a[0] for a in apps))
    print("Build target", apps[0][0], flush=True)
    run(cmd + ["-quiet", "build"], timeout=3600, cwd=folder)
    return apps[0][1]


def make_archive(project, tmp):
    folder, cmd, _ = project
    archive = tmp / "Build.xcarchive"
    print("Preparing an Xcode archive for OTA…", flush=True)
    run(cmd + ["-quiet", "-archivePath", archive, "archive"], cwd=folder, timeout=3600)
    return archive


def export(archive, tmp, args):
    if args.export_options:
        opts = plistlib.loads(Path(args.export_options).expanduser().read_bytes())
        check(opts.get("method") in ("release-testing", "ad-hoc", "enterprise") and
              opts.get("destination", "export") == "export", "Use a local Release Testing export options plist.")
    else:
        opts = {"method": "release-testing", "destination": "export", "signingStyle": "automatic",
                "manageAppVersionAndBuildNumber": False, "thinning": "<none>"}
        if args.team:
            opts["teamID"] = args.team
    path = tmp / "ExportOptions.plist"
    path.write_bytes(plistlib.dumps(opts))
    dest = tmp / "export"
    cmd = [XCODE, "-exportArchive", "-archivePath", archive, "-exportPath", dest, "-exportOptionsPlist", path]
    if args.provision:
        cmd.append("-allowProvisioningUpdates")
    run(cmd, timeout=1200)
    ipas = list(dest.glob("*.ipa"))
    check(len(ipas) == 1, "Xcode did not export a single IPA.")
    return ipas[0]


def archived_app(path):
    info = plistlib.loads((path / "Info.plist").read_bytes())
    name = info.get("ApplicationProperties", {}).get("ApplicationPath", "")
    app = (path / "Products" / name).resolve()
    check(app.is_relative_to(path.resolve()) and app.suffix == ".app", "Archive contains no unique iOS application.")
    return app


def profile(data):
    start = data.find(b"<?xml")
    end = data.find(b"</plist>", start)
    check(0 <= start < end, "Cannot read embedded provisioning profile.")
    return plistlib.loads(data[start:end + 8])


def inspect(path):
    """Check all iOS targets, excluding watch profiles that pair with a different device."""
    profiles = []
    if path.suffix == ".app" and path.is_dir():
        run(["/usr/bin/codesign", "--verify", "--deep", "--strict", path])
        info = plistlib.loads((path / "Info.plist").read_bytes())
        for part in [path, *path.rglob("*.appex"), *path.rglob("*.app")]:
            if "Watch" not in part.relative_to(path).parts:
                profiles.append(profile((part / "embedded.mobileprovision").read_bytes()))
    elif path.suffix == ".ipa" and path.is_file():
        with zipfile.ZipFile(path) as z:
            roots = [n[:-10] for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)]
            check(len(roots) == 1, "Expected one app inside the IPA.")
            root = roots[0]
            info = plistlib.loads(z.read(root + "Info.plist"))
            for entry in z.namelist():
                if entry.startswith(root) and "/Watch/" not in entry and re.search(r"\.(?:app|appex)/Info\.plist$", entry):
                    profiles.append(profile(z.read(entry[:-10] + "embedded.mobileprovision")))
    else:
        raise Problem("Expected a signed iPhoneOS .app or an exported .ipa.")
    check("iPhoneOS" in info.get("CFBundleSupportedPlatforms", []) or info.get("DTPlatformName") == "iphoneos",
          "Use a physical iOS device build.")
    check(profiles, "Missing signing profiles.")
    check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", info["CFBundleIdentifier"]), "Invalid bundle ID.")
    allowed = None
    distribution = True
    for p in profiles:
        check(p["ExpirationDate"].replace(tzinfo=dt.timezone.utc) > dt.datetime.now(dt.timezone.utc),
              "Provisioning profile expired. Rebuild before deploying.")
        distribution &= not p["Entitlements"].get("get-task-allow", False)
        if not p.get("ProvisionsAllDevices"):
            devices = {u.upper() for u in p.get("ProvisionedDevices", [])}
            check(devices, "App Store builds cannot be installed directly.")
            allowed = devices if allowed is None else allowed & devices
    return {"bundle": info["CFBundleIdentifier"], "version": str(info["CFBundleVersion"]),
            "team": profiles[0]["TeamIdentifier"][0], "allowed": allowed, "ota": distribution}


def eligible(meta, device):
    return device.get("udid") and (meta["allowed"] is None or device["udid"].upper() in meta["allowed"])


def ready_row(d, wait):
    """Use RoamRun's live CoreDevice status. A saved profile alone is insufficient."""
    def query(seconds):
        cmd = [RR, "status", d["id"], "--json"]
        if seconds:
            cmd += ["--wait", str(seconds)]
        rows = json.loads(run(cmd, 60 + seconds, (0, 1)).stdout)
        r = find(rows, d["id"])
        check(r.get("udid") == d["udid"], "Device identity changed. Check the pairing.")
        return r
    r = query(0)
    if r["state"] == "off":
        run([RR, "up", d["id"], "-d"], 85, (0, 1))
        r = query(0)
    if not r["ready"] and wait:
        r = query(wait)
    return r


def deliver(d, path, meta, launch, wait, before_install):
    if not eligible(meta, d):
        return "failed", "A profile excludes this device. Rebuild with the correct signing."
    r = ready_row(d, wait)
    if not r["ready"]:
        return "offline", "Device unavailable (" + r["state"] + ")"
    if r.get("locked"):
        return "locked", "Unlock the device"
    before_install()
    # Do not repeat an ambiguous transfer. A timeout may happen after installation.
    try:
        run([RR, "install", d["id"], path], 600)
    except Problem as ex:
        reason = str(ex)
        if not re.search(r"timed?\s*out|timeout|lost connection|disconnect", reason, re.I) and re.search(
                r"device is locked|unlock (?:the |your )?device|passcode.*required", reason, re.I):
            return "locked", "Unlock the device"
        return "failed", "Install failed or unconfirmed. Verify on device before retrying. " + reason
    if launch:
        try:
            run([XCRUN, "devicectl", "device", "process", "launch", "--device", d["udid"], meta["bundle"]], 75)
        except Problem as ex:
            return "installed", "Installed. Launch failed. " + str(ex)
    return "installed", "Installed and launched" if launch else "Installed"


def port_config():
    p = run(["/usr/bin/defaults", "read", BUNDLE, "otaPort"], accept=(0, 1))
    port = int(p.stdout.strip()) if p.returncode == 0 else 41443
    check(1024 <= port <= 65535 and port not in (443, 8443, 10000), "Unexpected OTA port in RoamRun.")
    return port


def tailnet():
    env = dict(os.environ, TAILSCALE_BE_CLI="1")
    state = json.loads(run([TS, "status", "--json"], env=env).stdout)
    host = state.get("Self", {}).get("DNSName", "").rstrip(".")
    check(state.get("BackendState") == "Running" and host.endswith(".ts.net") and
          host in (state.get("CertDomains") or []), "Tailscale or HTTPS is unavailable.")
    serve = json.loads(run([TS, "serve", "status", "--json"], env=env).stdout)
    port = port_config()
    check(not any((serve.get("AllowFunnel") or {}).values()), "Funnel is enabled. Check private access before publishing.")
    return f"https://{host}:{port}/", serve


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            h.update(chunk)
    return h.digest()


def verify_page(url, base, meta, size, request):
    status, _, page = request("GET", "/")
    if status != 200 or b"itms-services:" not in page or (base + "manifest.plist").encode() not in page:
        return False
    status, _, plist = request("GET", base + "manifest.plist")
    if status != 200:
        return False
    manifest = plistlib.loads(plist)["items"][0]
    data = manifest["metadata"]
    check(data["bundle-identifier"] == meta["bundle"] and data["bundle-version"] == meta["version"]
          and any(a["kind"] == "software-package" and a["url"] == url.rstrip("/") + base + "app.ipa"
                  for a in manifest["assets"]), "Unexpected OTA manifest.")
    status, length, _ = request("HEAD", base + "app.ipa")
    return status == 200 and length == size


def publish(ipa, supported):
    url, serve = tailnet()
    key = urlparse(url).netloc
    handlers = (serve.get("Web") or {}).get(key, {}).get("Handlers", {})
    proxy = handlers.get("/", {}).get("Proxy", "")
    port = urlparse(url).port
    if handlers or str(port) in (serve.get("TCP") or {}):
        stored = run(["/usr/bin/defaults", "read", BUNDLE, "otaServing"], accept=(0, 1))
        check(len(handlers) == 1 and re.fullmatch(r"http://127\.0\.0\.1:\d+/?", proxy)
              and f'"{port} {proxy}"' in stored.stdout, "OTA port is already in use.")
    run(["/usr/bin/open", "-gj", RR_APP])
    result = run([RR, "ota", ipa], 300)
    # RoamRun stores an IPA before the web listener appears. Check it separately.
    check(url in result.stdout and "WARNING:" not in result.stdout,
          "RoamRun stored the build but could not verify its private address.")
    import http.client
    import ssl
    meta = inspect(ipa)
    size = ipa.stat().st_size
    local = Path.home() / "Library/Application Support/RoamRun/ota" / meta["bundle"]
    sha = digest(ipa)
    match = next((f for f in local.glob("*/app.ipa") if f.stat().st_size == size and digest(f) == sha), None)
    check(match, "Could not verify the stored OTA build.")
    base = "/" + meta["bundle"] + "/" + match.parent.name + "/"
    u = urlparse(url)
    def request(method, path):
        conn = http.client.HTTPSConnection(u.hostname, u.port, timeout=4, context=ssl.create_default_context())
        try:
            conn.request(method, path, headers={"User-Agent": "deploy-ios/1.0"})
            resp = conn.getresponse()
            return resp.status, int(resp.getheader("Content-Length", "-1")), resp.read(1024 * 1024)
        finally:
            conn.close()
    for _ in range(10):
        try:
            expected, config = tailnet()
            check(url == expected, "Tailnet address changed during publication.")
            if key in (config.get("Web") or {}) and verify_page(url, base, meta, size, request):
                print("Private OTA page verified for", ", ".join(d["name"] for d in supported))
                print("Open in Safari and tap Install", url)
                return
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(4)
    raise Problem("IPA stored. OTA page not confirmed. Check RoamRun and Tailscale Serve before retrying.")


def ota(args, tmp, project, source, archive, meta, devices):
    if args.ota_ipa:
        ipa = Path(args.ota_ipa).expanduser().resolve(strict=True)
    elif source.suffix == ".ipa" and meta["ota"]:
        ipa = source
    else:
        if project:
            archive = make_archive(project, tmp)
        check(archive, "Supply --ota-ipa with a matching Release Testing IPA, or deploy from a project or archive.")
        ipa = export(archive, tmp, args)
    check(ipa.suffix == ".ipa", "Fallback requires an IPA.")
    release = inspect(ipa)
    check(release["ota"], "OTA requires Release Testing or Enterprise signing.")
    check(all(release[k] == meta[k] for k in ("bundle", "team", "version")),
          "OTA bundle ID, signing team or build number differs from the direct build.")
    covered = [d for d in devices if eligible(release, d)]
    check(covered, "The OTA profiles exclude the requested devices.")
    publish(ipa, covered)
    return covered


def jobs():
    return [read(p) for p in sorted((ROOT / "queue").glob("*/job.json"))]


def job_dir(job):
    check(re.fullmatch(r"[a-f0-9]{12}", job["key"]), "Invalid delivery ID.")
    return ROOT / "queue" / job["key"]


def save_job(job):
    store(job_dir(job) / "job.json", job)


def finish(job):
    """Only remove snapshots belonging to this tool, never a build in the project."""
    path = job_dir(job)
    if not job["pending"]:
        shutil.rmtree(path)
    else:
        save_job(job)


def supersede(bundle, chosen):
    targets = {d["id"] for d in chosen}
    for j in jobs():
        if j["bundle"] == bundle:
            j["pending"] = [t for t in j["pending"] if t["id"] not in targets]
            finish(j)


def enqueue(path, meta, devices, launch):
    now = time.time()
    job = dict(key=uuid.uuid4().hex[:12], created=now, bundle=meta["bundle"], team=meta["team"],
               version=meta["version"], launch=launch, suffix=path.suffix, pending=[])
    folder = job_dir(job)
    folder.mkdir(mode=0o700)
    try:
        run(["/usr/bin/ditto", path, folder / ("app" + path.suffix)], timeout=600)
        for d in devices:
            job["pending"].append(dict(id=d["id"], name=d["name"], udid=d["udid"],
                                       tries=0, due=now + 60, state="waiting"))
        save_job(job)
    except BaseException:
        shutil.rmtree(folder)
        raise
    print("Queued", job["key"], "for", ", ".join(d["name"] for d in devices), "(up to 24h)")
    return job


def retry(worker):
    if not jobs():
        return 0
    now = time.time()
    rows = None
    failed = False
    for j in jobs():
        if now >= j["created"] + TTL:
            print(j["key"], "expired")
            j["pending"].clear()
            finish(j)
            continue
        if not any(t["state"] == "waiting" and (not worker or t["due"] <= now) for t in j["pending"]):
            continue
        if rows is None:
            rows = inventory()
        check(j["suffix"] in (".app", ".ipa"), "Invalid job file type.")
        path = job_dir(j) / ("app" + j["suffix"])
        try:
            meta = inspect(path)
            check(all(meta[k] == j[k] for k in ("team", "bundle", "version")), "Queued build changed.")
        except (Problem, OSError, ValueError, KeyError, zipfile.BadZipFile) as ex:
            for t in j["pending"]:
                t.update(state="failed", message=str(ex)[:250])
            save_job(j)
            failed = True
            continue
        for t in j["pending"][:]:
            if t["state"] != "waiting" or (worker and t["due"] > now):
                continue
            def started():
                t["state"] = "install-unconfirmed"
                save_job(j)
            try:
                d = find(rows, t["id"])
                check(d["udid"] == t["udid"], "Paired device changed.")
                state, msg = deliver(d, path, meta, j["launch"], 0, started)
            except (Problem, OSError, KeyError, ValueError) as ex:
                state, msg = "failed", str(ex)
            print(j["key"], t["name"], msg)
            t["tries"] += 1
            if state == "installed":
                j["pending"].remove(t)
            elif state in ("offline", "locked") and t["tries"] < MAX_TRIES:
                t.update(state="waiting", due=time.time() + min(3600, 60 * 2**t["tries"]), message=msg[:250])
            else:
                t.update(state="failed", message=msg[:250])
                failed = True
            save_job(j)
        finish(j)
    return 1 if failed else 0


def cli():
    p = argparse.ArgumentParser(prog="deploy-ios", description="Deploy a signed iOS build to selected RoamRun devices.",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog="""Commands
  devices | status         Show saved destinations or query their live status
  doctor                   Check local prerequisites, signing and private HTTPS
  group NAME DEVICE ...    Save or replace a named set of devices
  groups | ungroup NAME    List groups or delete a group
  queue | retry            List jobs or try waiting devices now
  cancel JOB               Cancel queued delivery and remove its local copy
  setup                    Open RoamRun to enroll another paired device

Examples
  deploy-ios --device 'My Phone' --scheme MyApp --launch
  deploy-ios MyApp.xcworkspace --scheme MyApp --group testers --no-ota
  deploy-ios Build/MyApp.app --all --dry-run
  deploy-ios MyApp.xcarchive --device 'My Phone' --ota-only
A direct install uses an existing signing profile. Unreachable devices fall
back to a private, tailnet-visible OTA page if a distribution IPA is available.
Use --no-ota for direct delivery only. Queued or manual delivery exits 2.
""")
    p.add_argument("--version", action="version", version=VERSION)
    src = p.add_mutually_exclusive_group()
    src.add_argument("--project", help="Path to .xcodeproj")
    src.add_argument("--workspace", help="Path to .xcworkspace")
    p.add_argument("source", nargs="?", help="Project, workspace, directory, .app, .ipa or .xcarchive")
    p.add_argument("-d", "--device", action="append", default=[], help="Saved name or ID, repeatable")
    p.add_argument("-g", "--group", action="append", default=[], help="Group name, repeatable")
    p.add_argument("--all", action="store_true", help="Explicitly target all saved RoamRun devices")
    p.add_argument("-s", "--scheme")
    p.add_argument("--target", help="Select an application target from a multi-app scheme")
    p.add_argument("-c", "--configuration", default="Debug")
    p.add_argument("--team", help="Override the Xcode signing team")
    p.add_argument("--xcconfig", help="Xcode configuration file")
    p.add_argument("--setting", action="append", default=[], help="Extra Xcode KEY=VALUE, repeatable")
    p.add_argument("--launch", action="store_true", help="Also launch after direct installation")
    p.add_argument("--wait", type=int, default=8, help="Additional seconds to wait for each unavailable device")
    p.add_argument("--no-queue", action="store_true", help="Do not queue offline or locked devices")
    delivery = p.add_mutually_exclusive_group()
    delivery.add_argument("--no-ota", action="store_true", help="Never publish, use the direct bridge and queue")
    delivery.add_argument("--ota-only", action="store_true", help="Skip direct installs, publish for Safari")
    p.add_argument("--ota-ipa", help="Matching pre-exported Release Testing IPA for fallback")
    p.add_argument("--export-options", help="Custom local distribution ExportOptions.plist for manual signing")
    p.add_argument("--provision", action="store_true", help="Allow Xcode to contact Apple for signing updates")
    p.add_argument("--dry-run", action="store_true", help="Plan only, no build, install, queue or publication")
    p.add_argument("--build-only", action="store_true", help="Build and check signing locally without delivering")
    return p


def check_args(a):
    check(0 <= a.wait <= 600, "Use a wait between 0 and 600 seconds.")
    check(not (a.source and (a.project or a.workspace)), "Supply one source.")
    check(not (a.no_ota and (a.ota_ipa or a.export_options)), "OTA options require OTA delivery.")
    check(not (a.ota_only and (a.launch or a.build_only)), "OTA-only mode cannot launch or build only.")
    check(not (a.provision and a.dry_run), "Dry runs never update provisioning.")
    check(not (a.build_only and a.dry_run), "Choose either --dry-run or --build-only.")


def deploy(a, tmp):
    check_args(a)
    targets = [] if a.build_only and not (a.device or a.all or a.group) else selection(a, inventory())
    for d in targets:
        check(d.get("udid"), f"{d['name']} has no known UDID. Start its bridge in RoamRun once.")
        print("Target", d["name"], "·", d["state"])
    project = archive = path = None
    if a.source:
        path = Path(a.source).expanduser().resolve(strict=True)
    if path and path.suffix == ".xcarchive":
        archive, path = path, archived_app(path)
    elif not path or path.suffix not in (".app", ".ipa"):
        project = choose_project(a)
        if a.dry_run:
            print("Plan only. No build, installation or publication.")
            return 0
        if a.ota_only:
            archive = make_archive(project, tmp)
            path = archived_app(archive)
            project = None
        else:
            path = build(project, a)
    meta = inspect(path)
    print(meta["bundle"], "· build", meta["version"], "·", "distribution" if meta["ota"] else "development")
    if a.dry_run or a.build_only:
        for d in targets:
            print(d["name"], "·", "signing covers device" if eligible(meta, d) else "outside direct profile")
        if a.build_only:
            print("Checked", path)
        return 0 if all(eligible(meta, d) for d in targets) else 1
    with lock():
        return route(a, tmp, project, path, archive, meta, targets)


def route(a, tmp, project, path, archive, meta, targets):
    pending, offline = [], []
    failed = manual = False
    if a.ota_only:
        offline = targets[:]
    else:
        for d in targets:
            if eligible(meta, d):
                supersede(meta["bundle"], [d])
            try:
                state, msg = deliver(d, path, meta, a.launch, a.wait, lambda: None)
            except (Problem, ValueError, OSError, KeyError) as ex:
                state, msg = "failed", str(ex)
            print(d["name"], "·", msg, flush=True)
            if state == "locked":
                pending.append(d)
            elif state == "offline":
                offline.append(d)
            elif state == "failed":
                failed = True
    if offline and not a.no_ota:
        try:
            covered = ota(a, tmp, project, path, archive, meta, offline)
            supersede(meta["bundle"], covered)
            offline = [d for d in offline if d not in covered]
            manual = True
        except (Problem, OSError, ValueError, KeyError, zipfile.BadZipFile) as ex:
            print("OTA unavailable.", ex, file=sys.stderr)
    pending += offline
    if pending:
        if a.no_queue or a.ota_only:
            failed = True
            print("Undelivered", ", ".join(d["name"] for d in pending))
        else:
            enqueue(path, meta, pending, a.launch)
    return 1 if failed else (2 if pending or manual else 0)


def doctor():
    print("Selected app", Path(RR_APP).name)
    print(run([RR, "version"]).stdout.strip())
    print(run([XCODE, "-version"]).stdout.strip().splitlines()[0])
    rows = inventory()
    print(len(rows), "saved device(s)")
    for r in rows:
        print(r["name"], "·", r["state"], "·", "UDID known" if r.get("udid") else "needs first bridge")
    url, cfg = tailnet()
    print("Private HTTPS available. RoamRun OTA port", urlparse(url).port,
          "configured" if urlparse(url).netloc in (cfg.get("Web") or {}) else "unused")
    label = f"gui/{os.getuid()}/local.deploy-ios.retry"
    result = sp.run(["/bin/launchctl", "print", label], capture_output=True)
    print("Retry agent", "loaded" if result.returncode == 0 else "not loaded")
    profiles = collections.Counter()
    ids = run(["/usr/bin/security", "find-identity", "-v", "-p", "codesigning"]).stdout
    for folder in ("Developer/Xcode/UserData", "MobileDevice"):
        for f in (Path.home() / "Library" / folder / "Provisioning Profiles").glob("*.mobileprovision"):
            try:
                p = profile(f.read_bytes())
                if (p["ExpirationDate"].replace(tzinfo=dt.timezone.utc) < dt.datetime.now(dt.timezone.utc)
                    or "iOS" not in p["Platform"] or not p.get("ProvisionedDevices")
                    or not any(hashlib.sha1(b).hexdigest().upper() in ids for b in p["DeveloperCertificates"])):
                    continue
                profiles["dev" if p["Entitlements"].get("get-task-allow") else "adhoc"] += 1
            except (OSError, KeyError, Problem, ValueError, plistlib.InvalidFileException):
                pass
    print("Cached iOS profiles with a valid identity ·", profiles["dev"], "development ·", profiles["adhoc"], "ad hoc")
    if not profiles["adhoc"]:
        print("For OTA, export Release Testing first or allow Xcode provisioning for that project.")
    return int(bool(result.returncode))


def main(argv):
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    (ROOT / "queue").mkdir(mode=0o700, exist_ok=True)
    cmd = argv[0] if argv else ""
    if cmd in ("devices", "status", "doctor", "setup", "queue", "groups"):
        check(len(argv) == 1, f"Usage: deploy-ios {cmd}")
    if cmd == "setup":
        run(["/usr/bin/open", RR_APP])
        print("In RoamRun choose Add Device, select the paired device and its Tailscale peer, then Start Bridge.")
        return 0
    if cmd == "doctor":
        return doctor()
    if cmd in ("devices", "status"):
        rows = inventory() if cmd == "devices" else json.loads(run([RR, "status", "--json"], 120, (0, 1)).stdout)
        if not rows:
            print("No saved devices. Use deploy-ios setup.")
        for d in rows:
            print(d["name"], "·", d.get("network") or d["state"], "·",
                  "locked" if d.get("locked") else "ready" if d["ready"] else "unavailable")
        return 0
    if cmd in ("groups", "group", "ungroup", "queue", "cancel", "retry"):
        worker = argv == ["retry", "--due"]
        with lock(worker):
            if cmd == "retry":
                check(worker or len(argv) == 1, "Usage: deploy-ios retry")
                return retry(worker)
            if cmd == "queue":
                entries = jobs()
                for j in entries:
                    print(j["key"], j["bundle"], j["version"], "expires", time.ctime(j["created"] + TTL))
                    for t in j["pending"]:
                        print(" ", t["name"], t["state"], t["tries"], "retries", t.get("message", ""))
                if not entries:
                    print("Queue empty.")
            elif cmd == "cancel":
                check(len(argv) == 2, "Usage: deploy-ios cancel JOB")
                entry = next((j for j in jobs() if j["key"] == argv[1]), None)
                check(entry, "Unknown job. Run deploy-ios queue.")
                entry["pending"] = []
                finish(entry)
                print("Cancelled", entry["key"])
            else:
                groups(cmd, argv[1:])
        return 0
    a = cli().parse_args(argv)
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        return deploy(a, Path(folder))


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Problem, OSError, KeyError, ValueError, plistlib.InvalidFileException, zipfile.BadZipFile) as e:
        print("deploy-ios:", str(e), file=sys.stderr)
        sys.exit(1)
