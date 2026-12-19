"""Private, read-only OTA page for the computer running this checkout."""
import argparse
import contextlib
import fcntl
import html
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import ssl
import subprocess as sp
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse
import uuid
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy
from deploy import Problem, check

PORT = 41444  # separate from the optional RoamRun GUI on 41443
ROOT = deploy.ROOT / "page"
TEMPLATE = Path(__file__).with_name("ota.html")
EMPTY = """<div class="empty">
<svg width="54" height="54" viewBox="0 0 24 24" fill="none" stroke="currentColor"
 stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
<path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/></svg>
<h2>No builds yet</h2><p>Refresh after publishing a build from this Mac.</p></div>"""


def distribution(ipa):
    meta = deploy.inspect(ipa)
    check(meta["ota"], "Export Release Testing (Ad Hoc) or Enterprise. Development signing cannot install over the air.")
    check(meta["allowed"] is None or meta["allowed"], "No device is included in all provisioning profiles.")
    check(meta["version"].strip(), "Missing build number.")
    return meta


def store(ipa, url):
    # Publish only a complete private copy. Never serve a project directory or a user-supplied path.
    folder = ROOT / "builds"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".incoming-") as tmp:
        stage = Path(tmp) / "ready"
        stage.mkdir(mode=0o700)
        copy = stage / "app.ipa"
        shutil.copyfile(ipa, copy)
        copy.chmod(0o600)
        meta = distribution(copy)
        key = deploy.digest(copy).hex()
        data = {k: meta[k] for k in ("bundle", "title", "version", "marketing", "expires")}
        data.update(origin=url, created=time.time(), size=copy.stat().st_size)
        # Reject malformed XML metadata before making this entry visible.
        manifest(data, "https://example.invalid/")
        deploy.store(stage / "info.json", data)
        dest = folder / key
        if not dest.exists():
            stage.rename(dest)
        else:
            deploy.store(dest / "info.json", data)
        return key


def entry(key, url):
    folder = ROOT / "builds" / key
    path = folder / "app.ipa"
    if folder.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    data = deploy.read(folder / "info.json")
    if data and data["origin"] == url and data["expires"] > time.time() and data["size"] == path.stat().st_size:
        return data


def manifest(data, base):
    metadata = {"bundle-identifier": data["bundle"], "bundle-version": data["version"],
                "kind": "software", "title": data["title"]}
    assets = [{"kind": "software-package", "url": base + "app.ipa"}]
    return plistlib.dumps({"items": [{"assets": assets, "metadata": metadata}]})


def page(url):
    rows = []
    for folder in (ROOT / "builds").glob("*"):
        key = folder.name
        if not re.fullmatch("[0-9a-f]{64}", key):
            continue
        data = entry(key, url)
        if not data:
            continue
        link = "itms-services://?action=download-manifest&url=" + url + key + "/manifest.plist"
        version = (data["marketing"] + " · " if data["marketing"] else "") + "Build " + data["version"]
        stamp = time.strftime("%d %b %Y · %H:%M", time.gmtime(data["created"]))
        rows.append((data["created"], (
            f'<article><div><h2>{html.escape(data["title"])}</h2><p>{html.escape(version)}</p>'
            f'<small>{html.escape(data["bundle"])}<br>{stamp} UTC · {data["size"] / 1048576:.1f} MB</small></div>'
            f'<a href="{html.escape(link)}">Install</a></article>')))
    cards = "\n".join(row for _, row in sorted(rows, reverse=True))
    return TEMPLATE.read_text(encoding="utf-8").replace("$builds", cards or EMPTY).encode()


def byte_range(header, size):
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header)
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        return (max(0, size - int(last)), size - 1) if int(last) else None
    end = min(int(last), size - 1) if last else size - 1
    return (int(first), end) if int(first) <= end else None


class Handler(BaseHTTPRequestHandler):
    timeout = 25

    def log_message(self, *args):
        pass  # No IPs, request URLs, or user agents in logs.

    def headers_for(self, status, mime, size, **extra):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        for k, v in extra.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()

    def respond(self, mime, body):
        self.headers_for(200, mime, len(body))
        if self.command == "GET":
            self.wfile.write(body)

    def download(self, key, size):
        first, end, extra = 0, size - 1, {}
        if "Range" in self.headers:
            span = byte_range(self.headers["Range"], size)
            if not span:
                return self.headers_for(416, "text/plain", 0, Content_Range=f"bytes */{size}")
            first, end = span
            extra["Content_Range"] = f"bytes {first}-{end}/{size}"
        left = end - first + 1
        with (ROOT / "builds" / key / "app.ipa").open("rb") as stream:
            self.headers_for(206 if extra else 200, "application/octet-stream", left, Accept_Ranges="bytes", **extra)
            if self.command == "GET":
                stream.seek(first)
                while left:
                    block = stream.read(min(left, 256 * 1024))
                    if not block:
                        break
                    self.wfile.write(block)
                    left -= len(block)

    def do_GET(self):
        try:
            path = self.path.partition("?")[0]
            if path == "/":
                return self.respond("text/html; charset=utf-8", page(self.server.url))
            if path == "/health":
                return self.respond("text/plain", self.server.instance.encode())
            match = re.fullmatch(r"/([0-9a-f]{64})/(manifest\.plist|app\.ipa)", path)
            if match:
                key, name = match.groups()
                data = entry(key, self.server.url)
                if data:
                    if name == "manifest.plist":
                        return self.respond("application/xml", manifest(data, self.server.url + key + "/"))
                    return self.download(key, data["size"])
            self.headers_for(404, "text/plain", 0)
        except (ConnectionError, TimeoutError):
            pass

    do_HEAD = do_GET


def server(url):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.url = url  # The Host header never determines an install URL.
    httpd.instance = uuid.uuid4().hex
    return httpd


def address(status, serve, owned=None):
    """Check all foreground sessions too. Never replace or reset another proxy."""
    host = status.get("Self", {}).get("DNSName", "").rstrip(".")
    check(status.get("BackendState") == "Running", "Connect this Mac to Tailscale first.")
    check(re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net", host)
          and host in (status.get("CertDomains") or []),
          "Enable MagicDNS and HTTPS certificates for this Mac at https://login.tailscale.com/admin/dns. "
          "Check the machine name first. HTTPS certificate names appear in public logs.")
    check(isinstance(serve, dict), "Cannot read Tailscale Serve status.")
    seen = False
    for cfg in [serve, *(serve.get("Foreground") or {}).values()]:
        check(not any((cfg.get("AllowFunnel") or {}).values()), "Funnel enabled. Check private access first.")
        web = {k: v for k, v in (cfg.get("Web") or {}).items() if k.endswith(f":{PORT}")}
        if web or str(PORT) in (cfg.get("TCP") or {}):
            handlers = web.get(f"{host}:{PORT}", {}).get("Handlers", {})
            check(owned and not seen and len(web) == 1 and list(handlers) == ["/"]
                  and handlers["/"].get("Proxy") == owned, f"Tailscale port {PORT} is busy. Nothing replaced.")
            seen = True
    check(not owned or seen, "Tailscale Serve has not registered this page.")
    return f"https://{host}:{PORT}/"


def ts():
    cli = deploy.TS if Path(deploy.TS).is_file() else shutil.which("tailscale")
    check(cli, "Install and sign in to Tailscale first.")
    return cli, dict(os.environ, TAILSCALE_BE_CLI="1")


def network(owned=None):
    cli, env = ts()
    def read(*args):
        return json.loads(deploy.run([cli, *args], env=env, timeout=12).stdout)
    return address(read("status", "--json"), read("serve", "status", "--json"), owned)


def request(url, method, path):
    parts = urlparse(url)
    conn = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=6, context=ssl.create_default_context())
    try:
        conn.request(method, path, headers={"User-Agent": "deploy-ios/1.0"})
        res = conn.getresponse()
        return res.status, int(res.getheader("Content-Length", "-1")), res.read(4 * 1024 * 1024)
    finally:
        conn.close()


def running():
    return deploy.read(ROOT / "running.json")


def healthy(state):
    url = network(state["proxy"])
    check(state["url"] == url, "Tailscale name changed. Run ./ota stop and ./ota again.")
    code, _, data = request(url, "GET", "/health")
    check(code == 200 and data == state["id"].encode(), "Could not verify the private OTA page.")
    return url


@contextlib.contextmanager
def lock(name):
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / name).open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem("Another OTA command is running. Retry shortly.")
        yield


def host():
    # Keep Serve in the foreground of this worker. Its route expires with the process.
    with lock("worker.lock"):
        url = network()
        cli, env = ts()
        with server(url) as httpd:
            target = f"http://127.0.0.1:{httpd.server_port}"
            state = {"id": httpd.instance, "proxy": target, "url": url}
            marker = ROOT / "running.json"
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            proc = sp.Popen([cli, "serve", f"--https={PORT}", target], env=env,
                            stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            try:
                deploy.store(marker, state)
                while proc.poll() is None and running() == state:
                    time.sleep(.25)
            finally:
                if running() == state:
                    marker.unlink(missing_ok=True)
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except sp.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                httpd.shutdown()


def active():
    try:
        with lock("worker.lock"):
            (ROOT / "running.json").unlink(missing_ok=True)
            return False
    except Problem:
        return True


def stop():
    if active():
        (ROOT / "running.json").unlink(missing_ok=True)
        for _ in range(80):
            if not active():
                return
            time.sleep(.1)
        raise Problem("Worker is still stopping. Check tailscale serve status.")


def preflight():
    if active():
        state = running()
        check(state, "Worker starting or stopping. Retry shortly.")
        return healthy(state)
    network()
    check(TEMPLATE.is_file(), "Missing pkg/ota.html. Restore the complete checkout.")
    return None


def start():
    existing = preflight()
    if existing:
        return existing
    # This process owns only the worker it creates and the worker's foreground Serve session.
    proc = sp.Popen([sys.executable, "-IB", str(Path(__file__).resolve()), "_worker"],
                    stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL,
                    start_new_session=True, cwd=ROOT)
    deadline = time.monotonic() + 35
    failure = "Tailscale Serve did not start. Check tailscale serve status and HTTPS access."
    try:
        while time.monotonic() < deadline and proc.poll() is None:
            time.sleep(.4)
            state = running()
            if state:
                try:
                    return healthy(state)
                except (Problem, OSError, http.client.HTTPException) as e:
                    failure = str(e)
        raise Problem(failure)
    except BaseException:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        raise


def publish(ipa):
    meta = distribution(ipa)
    with lock("command.lock"):
        url = start()
        key = store(ipa, url)

        def verify(method, path):
            return request(url, method, path)

        check(deploy.verify_page(url, "/" + key + "/", meta, ipa.stat().st_size, verify),
              "IPA stored but the page could not be verified. Check ./ota status.")
        print(f'{meta["title"]} · build {meta["version"]} · page, manifest and download verified')
        print("Open in Safari and tap Install", url)


def main(argv):
    if argv == ["_worker"]:
        return host()
    if argv in ([], ["status"], ["doctor"], ["stop"]):
        with lock("command.lock"):
            if argv == ["stop"]:
                stop()
                print("OTA page stopped. Stored builds retained.")
            elif argv in (["status"], ["doctor"]):
                if active() and running():
                    print("Private HTTPS verified", healthy(running()))
                else:
                    if argv == ["doctor"]:
                        network()
                        print(f"Private HTTPS available. Port {PORT} free.")
                    print("OTA page stopped.")
            else:
                print("Open in Safari", start())
        return
    parser = argparse.ArgumentParser(prog="./ota", description="Host this Mac's private iOS install page.",
        epilog="No arguments starts or reuses the page. Use doctor for HTTPS prerequisites, status to check "
               "the link, or stop to take it offline.")
    parser.add_argument("source", nargs="?", help="IPA, xcarchive, Xcode project, workspace or directory")
    parser.add_argument("--scheme", "-s")
    parser.add_argument("--configuration", "-c", default="Release")
    parser.add_argument("--team")
    parser.add_argument("--xcconfig")
    parser.add_argument("--setting", action="append", default=[])
    parser.add_argument("--export-options")
    parser.add_argument("--provision", action="store_true", help="Allow Xcode to update signing assets with Apple")
    parser.add_argument("--dry-run", action="store_true", help="Check locally without a build, export or publication")
    args = parser.parse_args(argv)
    args.workspace = args.project = None
    check(args.source or args.scheme, "Specify a project path or --scheme.")
    check(not (args.dry_run and args.provision), "Dry runs never update signing.")
    source = Path(args.source or ".").expanduser().resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        if source.suffix == ".ipa":
            ipa = source
        else:
            if not args.dry_run:
                # Detect missing HTTPS before a long archive. Recheck just before publication.
                with lock("command.lock"):
                    preflight()
            if source.suffix == ".xcarchive":
                meta = deploy.inspect(deploy.archived_app(source))
                print(meta["bundle"], "· build", meta["version"], "· archive requires distribution export")
                archive = source
            else:
                check(source.suffix != ".app", "Provide a Release Testing IPA, archive or Xcode project.")
                project = deploy.choose_project(args)
                if not args.dry_run:
                    archive = deploy.make_archive(project, tmp)
            if args.dry_run:
                print("No export or publication. Distribution signing is unverified.")
                return
            ipa = deploy.export(archive, tmp, args)
        if args.dry_run:
            meta = distribution(ipa)
            coverage = "Enterprise" if meta["allowed"] is None else f'{len(meta["allowed"])} eligible device(s)'
            print(meta["bundle"], "· build", meta["version"], "·", coverage, "· no publication")
        else:
            publish(ipa)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(sys.argv[1:])
    except (Problem, OSError, KeyError, ValueError, http.client.HTTPException, sp.SubprocessError,
            plistlib.InvalidFileException, zipfile.BadZipFile) as exc:
        print("ota:", exc, file=sys.stderr)
        sys.exit(1)
