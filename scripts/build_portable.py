"""Build a Windows x64 translation-only ZIP in a clean staging directory."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mt_config

from app_updates import VERSION
PACKAGE = f"OmniTrans-{VERSION}-Windows-x64-Portable"


def engine_files():
    files = {"engines/" + name + ".py" for name in (
        "rvdata", "krkr_xp3", "renpy_rpyc", "subtitle_lib", "comic_lib", "mtool_export")}
    for engine in mt_config.ENGINES.values():
        if engine.get("supported"):
            files.update(engine[key] for key in ("extractor", "applier") if engine.get(key))
    return sorted(files)


def verify(exe, files):
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(exe))
    for path in files:
        if archive.extract(os.path.normpath(path)) != (ROOT / path).read_bytes():
            raise RuntimeError(f"Bundled source mismatch: {path}")
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    if "catalog" in modules or "interest" in modules:
        raise RuntimeError("Unexpected discovery module in portable build")
    if not {"mt_config", "tkinterdnd2", "argparse", "av", "component_center", "subtitle_studio",
            "comic_studio", "subtitle_cues", "video_export", "task_center", "app_updates", "engines.comic_lib",
            "faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "numpy",
            "huggingface_hub._snapshot_download"} <= modules.keys():
        raise RuntimeError("Missing GUI or subtitle dependency")
    assets = {Path(path).as_posix() for path in archive.toc}
    for required in ("ctranslate2/ctranslate2.dll", "onnxruntime/capi/onnxruntime_providers_shared.dll",
                     "faster_whisper/assets/silero_vad_v6.onnx"):
        if required not in assets:
            raise RuntimeError(f"Missing speech runtime file: {required}")
    for path in archive.toc:
        if Path(path).name.lower() in {".env", "names.txt"} or path.lower().endswith(
                (".json", ".srt", ".vtt", ".ssa", ".ass", ".bak")):
            raise RuntimeError(f"Unexpected data file: {path}")


def main():
    if sys.platform != "win32" or sys.maxsize < 2**32 or os.environ.get("PROCESSOR_ARCHITECTURE") != "AMD64":
        raise SystemExit("Build with Windows x64 Python")
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist" / "Release")
    output = parser.parse_args().output_dir.resolve() / (PACKAGE + ".zip")
    if output.exists():
        raise SystemExit(f"Release already exists: {output}")
    files = ["mt_config.py", *engine_files()]
    with tempfile.TemporaryDirectory(prefix="OmniTrans-build-") as tmp:
        stage = Path(tmp)
        version = stage / "version.txt"
        numbers = (*map(int, VERSION.split(".")), 0)
        version.write_text(f"""VSVersionInfo(
            ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, fileType=1),
            kids=[StringFileInfo([StringTable('040904B0', [
                StringStruct('ProductName', 'OmniTrans'),
                StringStruct('FileDescription', 'OmniTrans Localization Workbench'),
                StringStruct('OriginalFilename', 'OmniTrans.exe'),
                StringStruct('FileVersion', '{VERSION}'),
                StringStruct('ProductVersion', '{VERSION}')])]),
                VarFileInfo([VarStruct('Translation', [1033, 1200])])])""", encoding="utf-8")
        command = [sys.executable, "-m", "PyInstaller", "--onefile", "--windowed",
                   "--name", "OmniTrans", "--collect-all", "tkinterdnd2",
                   "--collect-all", "av", "--exclude-module", "catalog", "--exclude-module", "interest",
                   "--exclude-module", "rapidocr_onnxruntime", "--exclude-module", "manga_ocr",
                   "--exclude-module", "torch", "--exclude-module", "transformers",
                   "--exclude-module", "cv2", "--exclude-module", "scipy",
                   "--exclude-module", "pandas", "--exclude-module", "tensorflow",
                   "--exclude-module", "polars", "--exclude-module", "_polars_runtime_32",
                   "--exclude-module", "sqlalchemy", "--exclude-module", "sympy",
                   "--exclude-module", "sklearn", "--exclude-module", "onnx",
                   "--hidden-import", "faster_whisper", "--collect-data", "faster_whisper",
                   "--collect-binaries", "ctranslate2", "--collect-binaries", "onnxruntime",
                   "--hidden-import", "huggingface_hub._snapshot_download",
                   "--copy-metadata", "faster-whisper", "--copy-metadata", "huggingface-hub",
                   "--copy-metadata", "ctranslate2", "--copy-metadata", "onnxruntime",
                   "--copy-metadata", "numpy", "--copy-metadata", "tokenizers",
                   "--exclude-module", "IPython", "--exclude-module", "matplotlib",
                   "--exclude-module", "pytest", "--exclude-module", "jsonschema",
                   "--hidden-import", "argparse", "--version-file", str(version),
                   "--workpath", str(stage / "build"), "--specpath", str(stage),
                   "--distpath", str(stage / "output"), "--log-level", "WARN"]
        for path in files:
            command.extend(("--add-data", f"{ROOT / path};{Path(path).parent}"))
        subprocess.run([*command, str(ROOT / "mt_gui.py")], cwd=ROOT, check=True)
        exe = stage / "output" / "OmniTrans.exe"
        verify(exe, files)
        package = stage / output.name
        with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.write(exe, exe.name)
            z.write(ROOT / "LICENSE", "LICENSE.txt")
            z.write(ROOT / "docs" / "portable.zh-CN.txt", "使用说明.txt")
        with zipfile.ZipFile(package) as z:
            if z.testzip() is not None:
                raise RuntimeError("Package CRC check failed")
        output.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(output.parent).free <= package.stat().st_size:
            raise SystemExit("Insufficient space for release archive")
        with package.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        print(output, "engines", len(files) - 1, "bytes", output.stat().st_size)
        print("SHA256", hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
