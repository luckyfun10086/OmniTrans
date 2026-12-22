"""Offline import, selection and installation-path checks."""
import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import component_center as cc


class ComponentsTest(TestCase):
    def test_packaged_speech_needs_neither_pip_nor_python(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(cc.mt_config, "_external_python", side_effect=AssertionError), \
                patch.object(cc, "ensure_runtime", side_effect=AssertionError), \
                patch.object(cc, "run", side_effect=AssertionError), \
                patch("importlib.util.find_spec", return_value=object()) as find:
            self.assertEqual(cc.probe(None)["speech"], "bundled")
            find.assert_called_with("faster_whisper")
            self.assertEqual(cc.install(["speech"], Mock())[1]["speech"], "bundled")

    def test_common_install_omits_bundled_engine(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(cc, "ensure_runtime", return_value="py"), \
                patch.object(cc, "probe", side_effect=[{"image": ""}, {"image": "10"}]), \
                patch.object(cc, "run") as run:
            cc.install(["speech", "image"], Mock())
            self.assertIn("Pillow", run.call_args.args[0])
            self.assertNotIn("faster-whisper", run.call_args.args[0])

    def test_actual_probe(self):
        result = cc.probe(sys.executable, ["image"])
        self.assertEqual(result["python"], sys.version.split()[0])
        self.assertTrue(cc.ready(result["image"]))

    def test_installs_missing_only_and_verifies_same_runtime(self):
        with patch.object(cc, "ensure_runtime", return_value="py") as runtime, \
                patch.object(cc, "probe", side_effect=[{"speech": "", "image": "10"},
                                                      {"speech": "1", "image": "10"}]) as probe, \
                patch.object(cc, "run") as run:
            cc.install(["speech", "image"], Mock())
            runtime.assert_called_once()
            self.assertEqual(probe.call_args.args[0], "py")
            self.assertEqual(run.call_args.args[0][0], "py")
            self.assertEqual(run.call_args.args[0][-1], "faster-whisper")
            self.assertNotIn("Pillow", run.call_args.args[0])

    def test_absent_python(self):
        with patch.object(cc, "runtime", side_effect=[None, "python.exe"]), \
                patch.object(cc.shutil, "which", return_value="winget.exe"), \
                patch.object(cc, "run") as run:
            self.assertEqual(cc.ensure_runtime(Mock()), "python.exe")
            self.assertIn("Python.Python.3.11", run.call_args.args[0])

    def test_import_failure_is_not_success(self):
        with patch.object(cc, "ensure_runtime", return_value="py"), \
                patch.object(cc, "probe", return_value={"ocr": "!DLL missing"}), \
                patch.object(cc, "run"):
            with self.assertRaisesRegex(RuntimeError, "DLL missing"):
                cc.install(["ocr"], Mock())

    def test_never_pass_arbitrary_module_to_pip(self):
        with patch.object(cc, "run") as run:
            with self.assertRaises(ValueError):
                cc.install(["unknown"], Mock())
            run.assert_not_called()


if __name__ == "__main__":
    main(verbosity=2)
