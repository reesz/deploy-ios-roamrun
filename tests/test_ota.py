"""Private OTA tests use locally generated IPA fixtures and loopback only."""
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import plistlib
import subprocess as sp
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_deploy import dep, ipa, provisioned
import ota

HOST = "builder.example." + "ts.net"
URL = f"https://{HOST}:41444/"
STATE = dict(BackendState="Running", Self={"DNSName": HOST + "."}, CertDomains=[HOST])


class PageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = patch.object(ota, "ROOT", self.root / "private")
        p.start()
        self.addCleanup(p.stop)
        self.file = Path(ipa(self.root / "demo.ipa"))
        self.meta = dep.inspect(self.file)

    def test_detects_this_mac_and_refuses_other_owners(self):
        self.assertEqual(ota.address(STATE, {}), URL)
        for cfg in ({"TCP": {"41444": {"HTTPS": True}}},
                    {"Foreground": {"abc": {"Web": {HOST + ":41444": {}}}}},
                    {"AllowFunnel": {HOST + ":443": True}},
                    {"Foreground": {"abc": {"AllowFunnel": {HOST + ":443": True}}}}):
            with self.assertRaises(dep.Problem):
                ota.address(STATE, cfg)
        for status in (dict(STATE, CertDomains=[]), dict(STATE, BackendState="Stopped"), {}):
            with self.assertRaises(dep.Problem):
                ota.address(status, {})
        self.assertEqual(ota.address(STATE, {"TCP": {"41443": {"HTTPS": True}}}), URL)

    def test_page_never_reuses_builds_from_a_different_host(self):
        key = ota.store(self.file, URL)
        other = URL.replace("builder.", "other.")
        self.assertIn(b"No builds yet", ota.page(other))
        self.assertIsNone(ota.entry(key, other))

    def test_own_foreground_proxy_and_funnel_guard(self):
        target = "http://127.0.0.1:31123"
        cfg = {"Foreground": {"abc": {"Web": {HOST + ":41444": {"Handlers": {"/": {"Proxy": target}}}}}}}
        self.assertEqual(ota.address(STATE, cfg, target), URL)
        with self.assertRaises(dep.Problem):
            ota.address(STATE, cfg, target + "1")
        with patch.object(ota, "ts", return_value=("tailscale", {})), \
                patch.object(dep, "run", side_effect=[sp.CompletedProcess([], 0, json.dumps(d))
                    for d in (STATE, dict(cfg, AllowFunnel={"any:443": True}))]), self.assertRaises(dep.Problem):
            ota.network(target)

    def test_client_dry_run_uses_no_tailscale_or_roamrun(self):
        with patch.object(ota, "start", side_effect=AssertionError), patch.object(dep, "run", side_effect=AssertionError):
            with contextlib.redirect_stdout(io.StringIO()):
                ota.main([str(self.file), "--dry-run"])
        self.assertFalse(ota.ROOT.exists())

    def test_xcode_project_archives_release_and_exports_without_roamrun(self):
        project = self.root / "Demo.xcodeproj"
        project.mkdir()
        with patch.object(ota, "preflight"), \
                patch.object(dep, "make_archive", return_value=self.root / "Demo.xcarchive") as archive, \
                patch.object(dep, "export", return_value=self.file) as export, \
                patch.object(ota, "publish") as publish, contextlib.redirect_stdout(io.StringIO()):
            ota.main([str(project), "--scheme", "Demo"])
            self.assertIn("Release", archive.call_args.args[0][1])
            self.assertFalse(export.call_args.args[2].provision)
            self.assertEqual(publish.call_args.args[0], self.file)

    def test_missing_https_does_not_start_xcode(self):
        with patch.object(ota, "network", side_effect=dep.Problem("No HTTPS")), \
                patch.object(dep, "run", side_effect=AssertionError), self.assertRaisesRegex(dep.Problem, "No HTTPS"):
            ota.main([str(self.root), "--scheme", "Demo"])

    def test_ineligible_never_started(self):
        for kind in (dict(dev=True), dict(days=-1), dict(devices=[]), dict(ext=["OTHER"])):
            with patch.object(ota, "start", side_effect=AssertionError), self.assertRaises(dep.Problem):
                ota.main([ipa(self.root / "bad.ipa", **kind)])

    def test_empty_and_install_page(self):
        self.assertIn(b"No builds yet", ota.page(URL))
        info = dict(CFBundleIdentifier="test.demo", CFBundleVersion="47", CFBundleDisplayName="A <B> & C",
                    CFBundleShortVersionString="1.2", DTPlatformName="iphoneos")
        with ZipFile(self.file, "w") as z:
            z.writestr("Payload/A.app/Info.plist", plistlib.dumps(info))
            z.writestr("Payload/A.app/embedded.mobileprovision", provisioned(["PHONE1"], False))
        key = ota.store(self.file, URL)
        self.assertEqual(ota.store(self.file, URL), key)
        page = ota.page(URL).decode()
        self.assertEqual(page.count("itms-services://"), 1)
        self.assertIn("A &lt;B&gt; &amp; C", page)
        self.assertIn("1.2", page)
        self.assertNotIn("PHONE1", page)
        self.assertNotIn("TESTTEAM", page)
        self.assertNotIn(str(self.root), page)
        self.assertIn(URL + key + "/manifest.plist", page)
        self.assertFalse((ota.ROOT / "builds" / key / "app.ipa").stat().st_mode & 0o077)

    def test_cli_from_outside_checkout(self):
        root = Path(__file__).resolve().parents[1]
        for cmd in ([str(root / "ota")], [str(root / "pkg/deploy.py"), "ota"]):
            result = sp.run([*cmd, str(self.file), "--dry-run"], capture_output=True,
                            cwd=self.root, env=dict(os.environ, HOME=str(self.root)))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"test.demo", result.stdout)

    def test_manifest_http_and_ipa(self):
        key = ota.store(self.file, URL)
        server = ota.server(URL)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def request(method, path, headers=None):
            h = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                h.request(method, path, headers={"Host": "wrong.invalid", **(headers or {})})
                reply = h.getresponse()
                return reply.status, int(reply.getheader("Content-Length", "-1")), reply.read()
            finally:
                h.close()

        base = "/" + key + "/"
        self.assertTrue(dep.verify_page(URL, base, self.meta, self.file.stat().st_size, request))
        manifest = plistlib.loads(request("GET", base + "manifest.plist")[2])["items"][0]
        self.assertEqual(manifest["metadata"]["title"], "test.demo")
        self.assertEqual(manifest["metadata"]["kind"], "software")
        self.assertEqual(request("GET", base + "app.ipa")[2], self.file.read_bytes())
        for value, data in [("bytes=1-7", self.file.read_bytes()[1:8]), ("bytes=-10", self.file.read_bytes()[-10:]),
                            ("bytes=25-", self.file.read_bytes()[25:])]:
            self.assertEqual(request("GET", base + "app.ipa", {"Range": value}), (206, len(data), data))
        self.assertEqual(request("GET", base + "app.ipa", {"Range": "bytes=900000-999999"})[0], 416)
        for path in ("/.git/config", "/../run.json", "/%2e%2e/run.json", base + "info.json", "/bogus/app.ipa"):
            self.assertEqual(request("GET", path)[0], 404)
        self.assertGreaterEqual(request("POST", "/")[0], 400)
        with patch.object(time, "time", return_value=time.time() + 200 * 86400):
            self.assertEqual(request("GET", base + "app.ipa")[0], 404)
            self.assertIn(b"No builds yet", request("GET", "/")[2])


if __name__ == "__main__":
    unittest.main()
