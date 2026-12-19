import datetime
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from contextlib import redirect_stdout, redirect_stderr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pkg"))
import deploy as dep


def row(n, state="ready"):
    return dict(name="Test Phone " + n, id="id-" + n, udid="PHONE" + n, state=state,
                ready=state in ("ready", "locked"), locked=state == "locked")


def provisioned(devices, dev, days=180):
    return plistlib.dumps(dict(ExpirationDate=datetime.datetime.utcnow() + datetime.timedelta(days=days),
        TeamIdentifier=["TESTTEAM"], Entitlements={"get-task-allow": dev}, ProvisionedDevices=devices))


def ipa(path, version="8", devices=("PHONE1","PHONE2"), dev=False, days=180, ext=None):
    info = plistlib.dumps(dict(CFBundleIdentifier="test.demo",CFBundleVersion=version,DTPlatformName="iphoneos"))
    with ZipFile(path,"w") as f:
        base = "Payload/Demo.app/"
        f.writestr(base+"Info.plist",info)
        f.writestr(base+"embedded.mobileprovision",provisioned(devices, dev, days))
        if ext is not None:
            f.writestr(base+"PlugIns/Widget.appex/Info.plist",info)
            f.writestr(base+"PlugIns/Widget.appex/embedded.mobileprovision",provisioned(ext,dev))
    return str(path)


class RoamRunSelectionTest(unittest.TestCase):
    def test_prefers_complete_handoff_bundle(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            stock = ("/Applications/RoamRun.app", "/opt/homebrew/bin/roamrun")
            self.assertEqual(dep.roamrun_paths(home), stock)
            app = home / "Applications/RoamRun Handoff.app"
            binary = app / "Contents/MacOS/RoamRun"
            helper = app / "Contents/Resources/deploy-ios-bridge"
            binary.parent.mkdir(parents=True)
            binary.touch(mode=0o755)
            self.assertEqual(dep.roamrun_paths(home), stock)
            helper.parent.mkdir()
            helper.touch()
            self.assertEqual(dep.roamrun_paths(home), (str(app), str(binary)))
            binary.chmod(0o600)
            self.assertEqual(dep.roamrun_paths(home), stock)

    def test_setup_and_ota_use_selected_build(self):
        with tempfile.TemporaryDirectory() as root, patch.object(dep, "ROOT", Path(root)), \
                patch.object(dep, "RR_APP", "Selected.app"), patch.object(dep, "RR", "selected-cli"), \
                patch.object(dep, "run") as run, redirect_stdout(io.StringIO()):
            self.assertEqual(dep.main(["setup"]), 0)
            run.assert_called_once_with(["/usr/bin/open", "Selected.app"])
            run.reset_mock()
            run.side_effect = [None, dep.Problem("simulated OTA failure")]
            with patch.object(dep, "tailnet", return_value=("https://test.invalid:41443", {})), \
                    self.assertRaisesRegex(dep.Problem, "simulated OTA failure"):
                dep.publish("test.ipa", [])
            self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/open", "-gj", "Selected.app"])
            self.assertEqual(run.call_args_list[1].args[0], ["selected-cli", "ota", "test.ipa"])


class DeployTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.rows=[row("1"),row("2","waiting")]
        self.file=ipa(self.root/"demo app.ipa",dev=True)
        self.dist=ipa(self.root/"distribution.ipa")
        self.install=[]
        self.pub=[]
        self.call=[]
        self.error=None
        self.out=io.StringIO()
        for p in (patch.object(dep,"ROOT",self.root/"state"),patch.object(dep,"run",self.runner),
                  patch.object(dep,"publish",lambda p,devs:self.pub.append([d["id"] for d in devs])),
                  redirect_stdout(self.out), redirect_stderr(self.out)):
            p.__enter__()
            self.addCleanup(p.__exit__,None,None,None)
    def runner(self,args,*other,**kw):
        self.call.append(args)
        t,a,*rest=map(str,args)
        result=""
        code=0
        if t==dep.RR:
            if a=="devices":result=json.dumps(self.rows)
            elif a=="status":
                d=next(x for x in self.rows if x["id"]==rest[0])
                result=json.dumps([d]);code=int(not d["ready"])
            elif a=="install":
                self.install.append(rest[0])
                if self.error: raise dep.Problem(self.error)
            elif a=="up":
                next(x for x in self.rows if x["id"]==rest[0]).update(state="ready",ready=True)
            else:raise AssertionError(args)
        elif t=="/usr/bin/ditto":
            if Path(a).is_dir():shutil.copytree(a,rest[0])
            else:shutil.copy2(a,rest[0])
        elif t==dep.XCRUN:
            self.assertEqual(rest[:3],["device","process","launch"])
        elif t==dep.XCODE:
            if "-exportArchive" in args:
                opts=plistlib.loads(Path(args[args.index("-exportOptionsPlist")+1]).read_bytes())
                self.assertEqual(opts["method"],"release-testing")
                dest=Path(args[args.index("-exportPath")+1]);dest.mkdir()
                shutil.copy2(self.dist,dest/"fromarchive.ipa")
            else: raise AssertionError(args)
        elif t!="/usr/bin/codesign":raise AssertionError(args)
        return sp.CompletedProcess(args,code,result,"")
    def cli(self,*args):return dep.main(list(args))
    def test_explicit_target(self):
        with self.assertRaises(dep.Problem):self.cli(self.file)
        with self.assertRaises(dep.Problem):self.cli(self.file,"--device","made-up")
        self.assertEqual(self.install,[])
    def test_dry(self):
        self.assertEqual(self.cli(self.file,"--all","--dry-run"),0)
        self.assertFalse(dep.jobs() or self.install or self.pub)
    def test_split_group(self):
        self.cli("group","lab","Test Phone 1","Test Phone 2")
        self.assertEqual(self.cli(self.file,"--group","lab","-d","Test Phone 1","--ota-ipa",self.dist),2)
        self.assertEqual(self.install,["id-1"])
        self.assertEqual(self.pub,[["id-2"]])
        self.assertFalse(dep.jobs())
    def test_offline_snapshot_and_backoff(self):
        self.assertEqual(self.cli(self.file,"--all","--no-ota","--launch"),2)
        self.assertEqual(self.install,["id-1"])
        self.assertTrue(any(c[0]==dep.XCRUN for c in self.call))
        j,=dep.jobs()
        self.assertEqual(j["pending"][0]["id"],"id-2")
        Path(self.file).unlink()
        self.cli("retry","--due")
        self.assertEqual(dep.jobs()[0]["pending"][0]["tries"],0)
        self.cli("retry")
        self.assertEqual(dep.jobs()[0]["pending"][0]["tries"],1)
        self.rows[1]=row("2")
        self.cli("retry")
        self.cli("retry")
        self.assertEqual(self.install,["id-1","id-2"])
        self.assertFalse(dep.jobs())
    def test_cold_then_reconnect(self):
        self.rows[1]=row("2","off")
        self.assertEqual(self.cli(self.file,"--device","Test Phone 2"),0)
        self.assertEqual(self.install,["id-2"])
    def test_locked_no_publication(self):
        self.rows[0]=row("1","locked")
        self.assertEqual(self.cli(self.dist,"-d","Test Phone 1"),2)
        self.assertTrue(dep.jobs())
        self.assertFalse(self.pub or self.install)
    def test_supersede_cancel(self):
        self.cli(self.file,"-d","Test Phone 2")
        old,=dep.jobs()
        self.cli(self.file,"-d","Test Phone 2")
        new,=dep.jobs()
        self.assertNotEqual(old["key"],new["key"])
        self.assertFalse(dep.job_dir(old).exists())
        self.cli("cancel",new["key"])
        self.assertFalse(dep.jobs())
    def test_id_change_stops(self):
        self.cli(self.file,"-d","Test Phone 2")
        self.rows[1]=dict(row("2"),udid="PHONE1")
        self.assertEqual(self.cli("retry"),1)
        self.assertFalse(self.install)
        self.assertEqual(dep.jobs()[0]["pending"][0]["state"],"failed")
    def test_timeout_not_repeated(self):
        self.cli(self.file,"-d","Test Phone 2")
        self.error="Install timed out after starting. Device not connected."
        self.rows[1]=row("2")
        self.assertEqual(self.cli("retry"),1)
        self.cli("retry")
        self.assertEqual(self.install,["id-2"])
        self.assertFalse(self.pub)
    def test_expiration(self):
        self.cli(self.file,"-d","Test Phone 2")
        j,=dep.jobs()
        j["created"]-=dep.TTL+1
        dep.save_job(j)
        self.cli("retry","--due")
        self.assertFalse(dep.jobs())
    def test_profile_checks(self):
        for kwargs in ({"days":-1},{"devices":[]}):
            with self.assertRaises(dep.Problem):self.cli(ipa(self.root/"bad.ipa",**kwargs),"--all")
        self.assertEqual(self.cli(ipa(self.root/"bad.ipa",ext=["PHONE2"]),"-d","Test Phone 1"),1)
        self.assertFalse(self.pub or self.install or dep.jobs())
    def test_ota_only(self):
        self.assertEqual(self.cli(self.dist,"--all","--ota-only"),2)
        self.assertEqual(self.pub,[["id-1","id-2"]])
        self.assertEqual(self.cli(self.file,"--all","--ota-only"),1)
        self.assertEqual(len(self.pub),1)
        self.assertFalse(self.install or dep.jobs())
    def test_mismatch_and_unavailable_ota(self):
        bad=ipa(self.root/"bad.ipa",version="6")
        self.cli(self.file,"-d","Test Phone 2","--ota-ipa",bad)
        self.assertFalse(self.pub)
        self.assertTrue(dep.jobs())
    def test_publication_error(self):
        with patch.object(dep,"publish",side_effect=dep.Problem("No certificate")):
            self.assertEqual(self.cli(self.dist,"-d","Test Phone 2"),2)
        self.assertTrue(dep.jobs())
    def test_archive_fallback(self):
        archive=self.root/"Demo.xcarchive"
        target=archive/"Products/Applications/Demo.app"
        target.mkdir(parents=True)
        (archive/"Info.plist").write_bytes(plistlib.dumps({"ApplicationProperties":{"ApplicationPath":"Applications/Demo.app"}}))
        with ZipFile(self.file) as z:
            for n in z.namelist():(target/Path(n).name).write_bytes(z.read(n))
        self.assertEqual(self.cli(str(archive),"--all"),2)
        self.assertEqual(self.pub,[["id-2"]])
        self.assertIn("id-1",self.install)
        self.assertFalse(any("-allowProvisioningUpdates" in c for c in self.call))
    def test_group_pins_saved_id(self):
        self.cli("group","lab","Test Phone 1")
        self.rows[0]["id"]="new"
        with self.assertRaises(dep.Problem):self.cli(self.file,"--group","lab")
        self.assertFalse(self.install)
    def test_workspace_selection(self):
        folder=self.root/"iOS demo";folder.mkdir()
        (folder/"App.xcworkspace").mkdir()
        (folder/"App.xcodeproj").mkdir()
        self.assertEqual(self.cli(str(folder),"--all","--scheme","Main","--dry-run"),0)
        self.assertIn("App.xcworkspace",self.out.getvalue())
        (folder/"Other.xcworkspace").mkdir()
        with self.assertRaises(dep.Problem):self.cli(str(folder),"--all","--scheme","Main","--dry-run")
    def test_stops_on_export_upload(self):
        bad=self.root/"bad.plist";bad.write_bytes(plistlib.dumps(dict(method="app-store-connect",destination="upload")))
        args=dep.cli().parse_args(["--export-options",str(bad)])
        with self.assertRaises(dep.Problem):dep.export(self.root,self.root,args)
        self.assertFalse(self.call)
    def test_https_manifest_verification(self):
        base="/test.demo/1.0-8-20261218/"
        url="https://builds.example.invalid:41443/"
        meta={"bundle":"test.demo", "version":"8"}
        def fake(method,path):
            if path=="/":
                return 200,100,b'itms-services://?url='+base.encode()+b"manifest.plist"
            if path==base+"manifest.plist":
                p={"items":[{"metadata":{"bundle-identifier":"test.demo","bundle-version":"8"},
                    "assets":[{"kind":"software-package","url":url.rstrip("/")+base+"app.ipa"}]}]}
                return 200,100,plistlib.dumps(p)
            self.assertEqual((method,path),("HEAD",base+"app.ipa"))
            return 200,5642,b""
        self.assertTrue(dep.verify_page(url,base,meta,5642,fake))
        self.assertFalse(dep.verify_page(url,base,meta,123,fake))
        with self.assertRaises(dep.Problem):dep.verify_page(url,base,dict(meta, version="7"),5642,fake)
    def test_funnel_stops_publication(self):
        def fake(command,*args,**kwargs):
            if command[0]==dep.TS:
                state=dict(BackendState="Running",Self={"DNSName":"builds.private.ts.net."},
                           CertDomains=["builds.private.ts.net"])
                cfg={"AllowFunnel":{"builds.private.ts.net:443":True}}
                return sp.CompletedProcess(command,0,json.dumps(state if command[1]=="status" else cfg),"")
            return sp.CompletedProcess(command,1,"","")
        with patch.object(dep,"run",fake),self.assertRaises(dep.Problem):dep.tailnet()


if __name__=="__main__":
    unittest.main()
