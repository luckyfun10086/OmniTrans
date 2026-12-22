"""Release checks with local streams only."""
import hashlib
from io import BytesIO
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app_updates as u


class UpdateTests(TestCase):
    def setUp(self):
        self.data = b"synthetic installer stream"
        name = "OmniTrans-4.1.0-Windows-x64-Setup.exe"
        self.release = {"tag_name":"v4.1.0", "assets":[{"name":name,
            "browser_download_url":f"{u.RELEASES}/download/v4.1.0/{name}",
            "digest":"sha256:"+hashlib.sha256(self.data).hexdigest(), "size":len(self.data)}]}

    def test_version_order(self):
        self.assertIsNone(u.select_release(self.release,"4.10.0"))
        self.assertIsNone(u.select_release({**self.release,"prerelease":True}))
        self.assertIsNone(u.select_release({**self.release,"draft":True}))
        self.assertEqual(u.select_release(self.release,"4.0.2").tag,"v4.1.0")

    def test_foreign_source_or_missing_digest(self):
        for key in ("browser_download_url","digest"):
            with patch.dict(self.release["assets"][0],{key:"https://example.invalid"}):
                with self.assertRaises(ValueError):
                    u.select_release(self.release, "4.0.1")

    def test_download_rejects_changed_bytes_and_truncation(self):
        rel = u.select_release(self.release,"4.0.0")
        with tempfile.TemporaryDirectory() as tmp:
            for invalid in (self.data[:-1],self.data[::-1],self.data+b"."):
                with patch.object(u.urllib.request,"urlopen",return_value=BytesIO(invalid)):
                    with self.assertRaises(ValueError):
                        u.download(rel, lambda value:None, tmp)
                self.assertFalse(list(Path(tmp).iterdir()))
            progress = []
            with patch.object(u.urllib.request,"urlopen",return_value=BytesIO(self.data)):
                installer = u.download(rel,progress.append,tmp)
            self.assertEqual(installer.read_bytes(),self.data)
            self.assertEqual(progress[-1],100)


if __name__=="__main__":
    main(verbosity=2)
