import hashlib
import io
import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from favorite_app import __version__, updater
from favorite_app.update_ui import UpdateController

REPO = "tester/fav"
PAYLOAD = b"MZ new exe" * 1000

class FakeResponse(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self,*args):self.close()

def release_json(tag="v1.3", payload=PAYLOAD, **asset_changes):
    name=f"5ds_FAV_{tag.lstrip('v')}.exe"
    asset={"name":name,"size":len(payload),
           "digest":"sha256:"+hashlib.sha256(payload).hexdigest(),
           "browser_download_url":f"https://github.com/{REPO}/releases/download/{tag}/{name}"}
    asset.update(asset_changes)
    return {"tag_name":tag,"draft":False,"prerelease":False,"body":"変更点",
            "html_url":f"https://github.com/{REPO}/releases/tag/{tag}","assets":[asset]}

@patch.object(updater,"REPOSITORY",REPO)
class ReleaseTests(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(updater.parse_version("v1.2.0"),(1,2))
        self.assertGreater(updater.parse_version("1.10"),updater.parse_version("1.9"))
        with self.assertRaises(updater.UpdateError):updater.parse_version("1.2-beta")

    def test_newer_release_with_verified_asset(self):
        release=updater.parse_release(release_json(),"1.2")
        self.assertEqual((release.version,release.asset_name),("1.3","5ds_FAV_1.3.exe"))
        self.assertEqual(release.sha256,hashlib.sha256(PAYLOAD).hexdigest())

    def test_same_older_draft_and_prerelease_are_ignored(self):
        for data in (release_json("v1.2"),release_json("v1.1"),
                     {**release_json(),"draft":True},{**release_json(),"prerelease":True}):
            self.assertIsNone(updater.parse_release(data,"1.2"))

    def test_missing_digest_foreign_url_or_wrong_asset_are_rejected(self):
        for data in (release_json(digest=None),release_json(digest="sha1:abc"),
                     release_json(browser_download_url="https://example.com/5ds_FAV_1.3.exe"),
                     release_json(name="other.exe"),release_json(size=0)):
            with self.assertRaises(updater.UpdateError):updater.parse_release(data,"1.2")

    def test_fetch_uses_latest_release_api_and_reports_offline(self):
        opener=Mock(return_value=FakeResponse(json.dumps(release_json("v99")).encode()))
        self.assertEqual(updater.fetch_latest(opener).version,"99")
        self.assertEqual(opener.call_args[0][0].full_url,
                         f"https://api.github.com/repos/{REPO}/releases/latest")
        with self.assertRaises(updater.UpdateError):
            updater.fetch_latest(Mock(side_effect=OSError("offline")))

    def test_unconfigured_repository_never_connects(self):
        opener=Mock()
        with patch.object(updater,"REPOSITORY","OWNER/REPOSITORY"):
            self.assertIsNone(updater.fetch_latest(opener))
        opener.assert_not_called()

    def test_download_verifies_and_never_leaves_a_bad_exe(self):
        release=updater.parse_release(release_json(),"1.2")
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);seen=[]
            path=updater.download(release,folder,lambda d,t:seen.append((d,t)),
                                  Mock(return_value=FakeResponse(PAYLOAD)))
            self.assertEqual(path.read_bytes(),PAYLOAD)
            self.assertEqual(seen[-1],(len(PAYLOAD),len(PAYLOAD)))
            path.unlink()
            for body in (PAYLOAD[:-1]+b"X",PAYLOAD[:-5],PAYLOAD+b"extra"):
                with self.assertRaises(updater.UpdateError):
                    updater.download(release,folder,None,Mock(return_value=FakeResponse(body)))
                self.assertEqual(list(folder.iterdir()),[])

    def test_only_older_sibling_release_exe_is_deleted(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp).resolve();current=folder/"5ds_FAV_1.3.exe"
            old=folder/"5ds_FAV_1.2.exe";old.write_bytes(b"old")
            args=lambda path:["app",updater.REPLACE_FLAG,str(path)]
            self.assertEqual(updater.old_exe_from_args(args(old),current),old)
            for bad in (current,folder/"5ds_FAV_1.4.exe",folder/"other.exe",
                        folder/"sub"/"5ds_FAV_1.2.exe"):
                self.assertIsNone(updater.old_exe_from_args(args(bad),current))
            self.assertIsNone(updater.old_exe_from_args(args(old),None))
            self.assertIsNone(updater.old_exe_from_args(["app",updater.REPLACE_FLAG],current))
            self.assertTrue(updater.remove_old_exe(old))
            self.assertFalse(old.exists())

    def test_replacement_starts_new_exe_in_fresh_environment(self):
        popen=Mock();new=Path("C:/x/5ds_FAV_1.3.exe");old=Path("C:/x/5ds_FAV_1.2.exe")
        updater.launch_replacement(new,old,popen)
        args,kwargs=popen.call_args
        self.assertEqual(args[0],[str(new),updater.REPLACE_FLAG,str(old)])
        self.assertEqual(kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"],"1")

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw()
        self.folder=Path(tempfile.mkdtemp());self.exe=self.folder/"5ds_FAV_1.2.exe"
    def tearDown(self):
        try:self.root.destroy()
        except tk.TclError:pass  # the controller destroyed it after a successful update

    def controller(self,**kw):
        defaults=dict(exe=lambda:self.exe,ask=Mock(return_value=True),show_error=Mock(),
                      show_info=Mock(),launch=Mock())
        defaults.update(kw)
        return UpdateController(self.root,**defaults)

    def test_source_run_never_checks(self):
        fetch=Mock();c=self.controller(exe=lambda:None,fetch=fetch);c.start()
        fetch.assert_not_called();self.assertIsNone(c.poll_id)

    def test_no_update_or_offline_shows_nothing(self):
        for fetch in (Mock(return_value=None),Mock(side_effect=updater.UpdateError("x"))):
            c=self.controller(fetch=fetch)
            c._check();self.assertTrue(c.poll() is None)
            c.ask.assert_not_called();c.show_error.assert_not_called()

    def test_accept_downloads_then_restarts_new_exe(self):
        release=Mock(version="1.3",notes="変更点")
        new=self.folder/"5ds_FAV_1.3.exe"
        opened=[]
        def download(rel,folder,progress):
            opened.append(c.progress_window is not None)
            self.assertEqual(folder,self.folder);progress(5,10);progress(10,10);return new
        c=self.controller(fetch=Mock(return_value=release),download=download)
        c._check();c.poll()
        self.assertIn("1.3",c.ask.call_args[0][1]);self.assertIn(__version__,c.ask.call_args[0][1])
        for _ in range(500):  # the download runs on its worker thread
            if c.launch.called:break
            try:self.root.update()
            except tk.TclError:break
            time.sleep(0.01)
        self.assertEqual(opened,[True])
        c.launch.assert_called_once_with(new,self.exe)
        c.show_info.assert_called_once()

    def test_decline_or_failure_keeps_running(self):
        c=self.controller(fetch=Mock(return_value=Mock(version="1.3",notes="")),ask=Mock(return_value=False),
                          download=Mock())
        c._check();c.poll();c.download.assert_not_called();self.assertIsNone(c.progress_window)
        c=self.controller(download=Mock(side_effect=updater.UpdateError("SHA-256が一致しません")))
        c._open_progress("1.3");c._download(Mock(),self.folder);c.poll()
        self.assertIn("SHA-256",c.show_error.call_args[0][1])
        c.launch.assert_not_called();self.assertIsNone(c.progress_window)
        self.assertTrue(self.root.winfo_exists())

if __name__=="__main__":unittest.main()
