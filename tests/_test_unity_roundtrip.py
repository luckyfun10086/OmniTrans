# -*- coding: utf-8 -*-
"""Unity 提取与回写回归测试。使用合成 SerializedFile 和 UnityFS，不依赖游戏样本。"""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

try:
    import UnityPy
    from UnityPy.enums import ArchiveFlagsOld
    from UnityPy.files.BundleFile import BundleFile
    from UnityPy.streams import EndianBinaryWriter
except ImportError:
    print("SKIP：Unity 容器测试需要 UnityPy")
    sys.exit(0)


ROOT = Path(__file__).resolve().parents[1]
UNITY_VERSION = "2020.3.1f1"
MONOBEHAVIOUR = 114
TEXT_ASSET = 49


def aligned_strings(*strings):
    writer = EndianBinaryWriter(endian="<")
    for string in strings:
        writer.write_aligned_string(string)
    return writer.bytes


def serialized_asset(class_id, payload):
    """写入格式版本 17 的单对象资产，使用 UnityPy 内置类型树。"""
    metadata = EndianBinaryWriter(endian="<")
    metadata.write_string_to_null(UNITY_VERSION)
    metadata.write_int(19)  # StandaloneWindows64
    metadata.write_boolean(False)  # 文件不嵌入类型树
    metadata.write_int(1)  # 单个类型
    metadata.write_int(class_id)
    metadata.write_boolean(False)
    metadata.write_short(-1)
    if class_id == MONOBEHAVIOUR:
        metadata.write_bytes(bytes(16))  # 脚本 ID
    metadata.write_bytes(bytes(16))  # 类型哈希
    metadata.write_int(1)  # 单个对象
    metadata.align_stream(4)
    metadata.write_long(1)  # path_id
    metadata.write_u_int(0)  # 对象在数据区的偏移
    metadata.write_u_int(len(payload))
    metadata.write_int(0)  # 类型索引
    metadata.write_int(0)  # 本地脚本引用数
    metadata.write_int(0)  # 外部引用数
    metadata.write_string_to_null("")
    metadata_bytes = metadata.bytes
    data_offset = (20 + len(metadata_bytes) + 15) // 16 * 16
    header = struct.pack(">IIII", len(metadata_bytes), data_offset + len(payload), 17, data_offset)
    return (header + bytes(4) + metadata_bytes).ljust(data_offset, b"\0") + payload


def unityfs_bundle(asset_bytes):
    bundle = BundleFile.__new__(BundleFile)
    bundle.signature = "UnityFS"
    bundle.version = 6
    bundle.version_player = "5.x.x"
    bundle.version_engine = UNITY_VERSION
    bundle.dataflags = ArchiveFlagsOld(64)
    asset = UnityPy.load(asset_bytes).file
    asset.flags = 4
    bundle.files = {"CAB-fixture": asset}
    return bundle.save(packer="lz4")


def main():
    with tempfile.TemporaryDirectory(prefix="automt_unity_") as temp:
        root = Path(temp)
        engines = root / "engines"
        engines.mkdir()
        shutil.copy2(ROOT / "mt_config.py", root)
        for script in ("unity_extract.py", "unity_apply.py"):
            shutil.copy2(ROOT / "engines" / script, engines)

        game = root / "SyntheticUnity"
        data = game / "Fixture_Data"
        bundles = data / "StreamingAssets" / "aa"
        bundles.mkdir(parents=True)
        originals = {
            data / "level0": serialized_asset(MONOBEHAVIOUR, aligned_strings("おはよう")),
            bundles / "strings.bundle": unityfs_bundle(
                serialized_asset(MONOBEHAVIOUR, aligned_strings("こんにちは"))),
            data / "story.assets": serialized_asset(
                TEXT_ASSET, aligned_strings("Story", '{"line":"ありがとう。","id":7}')),
            data / "dialogue.assets": serialized_asset(
                TEXT_ASSET, aligned_strings("Dialogue", "さようなら。\nScene 2")),
        }
        for path, contents in originals.items():
            path.write_bytes(contents)
        leftover = data / "level1.automt.tmp"
        leftover.write_bytes(serialized_asset(MONOBEHAVIOUR, aligned_strings("のこりもの")))

        translation = {"おはよう": "早上好！", "こんにちは": "你好，欢迎！",
                       "ありがとう。": "谢谢您。", "さようなら。": "再见了。"}
        trfile = root / "translation.json"
        trfile.write_text(json.dumps(translation, ensure_ascii=False), encoding="utf-8")
        extracted = root / f"{game.name}_extracted.json"
        manifest = root / "unity_manifest.json"
        env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", TEMP=temp, TMP=temp)

        def run(script, *args):
            subprocess.run([sys.executable, str(engines / script), str(game), *args],
                           cwd=root, env=env, check=True, timeout=60)

        run("unity_extract.py")
        assert json.loads(extracted.read_text(encoding="utf-8")) == dict.fromkeys(translation, "")
        run("unity_apply.py", str(trfile))
        for path, contents in originals.items():
            assert Path(str(path) + ".automt.bak").read_bytes() == contents
            assert not Path(str(path) + ".automt.tmp").exists()

        run("unity_extract.py")
        assert json.loads(extracted.read_text(encoding="utf-8")) == dict.fromkeys(translation.values(), "")
        entries = json.loads(manifest.read_text(encoding="utf-8"))
        assert {data / entry["file"] for entry in entries} == set(originals)
        assert leftover.is_file()

        story = next(iter(UnityPy.load((data / "story.assets").read_bytes()).objects)).read()
        dialogue = next(iter(UnityPy.load((data / "dialogue.assets").read_bytes()).objects)).read()
        assert json.loads(story.m_Script) == {"line": "谢谢您。", "id": 7}
        assert dialogue.m_Script == "再见了。\nScene 2"
    print("ALL UNITY ROUND-TRIP TESTS PASS")


if __name__ == "__main__":
    main()
