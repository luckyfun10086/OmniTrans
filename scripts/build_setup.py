"""Wrap the checked portable payload in a per-user Windows installer."""
import argparse
import hashlib
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import zipfile

import build_portable as portable


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--iscc", default=shutil.which("iscc") or os.environ.get("ISCC"))
    parser.add_argument("--output-dir", type=Path, default=portable.ROOT/"dist"/"Release")
    args = parser.parse_args()
    if not args.iscc:
        parser.error("Install Inno Setup 6 and provide --iscc <path to ISCC.exe>")
    folder = args.output_dir.resolve()
    archive = folder/(portable.PACKAGE+".zip")
    version = portable.VERSION
    installer = folder/f"OmniTrans-{version}-Windows-x64-Setup.exe"
    with tempfile.TemporaryDirectory(prefix="OmniTrans-setup-") as tmp:
        payload = Path(tmp)/"payload"
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist()) != sorted(["OmniTrans.exe","LICENSE.txt","使用说明.txt"]):
                raise ValueError("Unexpected installer payload")
            z.extractall(payload)
        portable.verify(payload/"OmniTrans.exe", ["mt_config.py", *portable.engine_files()])
        subprocess.run([args.iscc,"/Qp",f"/DVersion={version}",f"/DPayload={payload}",
                        f"/DOutDir={tmp}",str(portable.ROOT/"scripts"/"OmniTrans.iss")], check=True)
        with (Path(tmp)/installer.name).open("rb") as src, installer.open("xb") as dst:
            shutil.copyfileobj(src,dst)
    checks = "".join(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n"
                     for file in (installer,archive))
    (folder/"SHA256SUMS.txt").write_text(checks,encoding="ascii")
    print(checks)


if __name__=="__main__":
    main()
