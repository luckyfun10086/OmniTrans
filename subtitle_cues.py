"""Shared subtitle timing, validation and bilingual text selection."""
from dataclasses import dataclass
from pathlib import Path
import re

from engines import subtitle_lib


def milliseconds(stamp):
    m = re.fullmatch(r"(?:(\d+):)?([0-5]?\d):([0-5]\d)(?:[.,](\d{1,3}))?", stamp.strip())
    if not m:
        raise ValueError("时间格式 / Time format  00:00:01.250")
    h, minute, second, fraction = m.groups()
    return ((int(h or 0) * 60 + int(minute)) * 60 + int(second)) * 1000 + int((fraction or "0").ljust(3, "0"))


def stamp(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{fraction:03}"


@dataclass
class Cue:
    start: int
    end: int
    source: str
    target: str = ""

    def validate(self):
        if self.start < 0 or self.end <= self.start:
            raise ValueError("结束时间必须晚于开始时间 / End must be after start")
        if not (self.source.strip() or self.target.strip()):
            raise ValueError("字幕不能为空 / Empty subtitle")


def load_cues(path, translations=None):
    path = Path(path)
    parsed = subtitle_lib.parse(path.read_bytes(), subtitle_lib._fmt_of(path.name))
    return parsed_cues(parsed, translations)


def parsed_cues(parsed, translations=None):
    cues = []
    for item in parsed["items"]:
        if item["kind"] == "raw":
            continue
        if item["kind"] == "dlg":
            a, b = item["pre"].split(",")[1:3]
        else:
            a, b = item["timing"].split("-->", 1)
            b = b.strip().split()[0] if b.strip() else ""
        source = item["text"]
        if not source.strip():
            continue
        target = (translations or {}).get(source, "")
        cues.append(Cue(milliseconds(a), milliseconds(b), source, target if isinstance(target, str) else ""))
    if not cues:
        raise ValueError("没有找到字幕条目 / No cues found")
    return cues


def timeline(cues, mode):
    for cue in cues:
        cue.validate()
        target = cue.target.strip()
        source = cue.source.strip()
        body = source if mode == "source" else (target or source)
        if mode == "both" and target and source and target != source:
            body = target + "\n" + source
        yield cue.start, cue.end, body


def export_cues(path, cues, mode="both"):
    path = Path(path)
    vtt = path.suffix.lower() == ".vtt"
    if not vtt and path.suffix.lower() != ".srt":
        raise ValueError("请选择 SRT 或 VTT / Choose SRT or VTT")
    blocks = ["WEBVTT"] if vtt else []
    for i, (start, end, body) in enumerate(timeline(cues, mode), 1):
        timing = f"{stamp(start)} --> {stamp(end)}"
        if not vtt:
            timing = timing.replace(".", ",")
        blocks.append(f"{i}\n{timing}\n{body}")
    with path.open("x", encoding="utf-8", newline="\r\n") as f:
        f.write("\n\n".join(blocks) + "\n")
