"""Offline video export using the same PyAV runtime as speech recognition."""
from __future__ import annotations

from fractions import Fraction
import io
import math
import os
from pathlib import Path
import tempfile

from subtitle_cues import stamp


def _caption(body, width, height):
    """Make a small neutral-colour YUV overlay once per subtitle change."""
    import numpy as np
    from PIL import Image, ImageDraw
    from engines.comic_lib import _h_layout, find_font, require_font

    require_font()
    measure = ImageDraw.Draw(Image.new("L", (1, 1)))
    size = max(10, round(min(height * .052, width * .069)))
    while True:
        font = find_font(size)
        stroke = max(1, round(size * .065))
        lines = _h_layout(measure, body, font, int(width * .9) - 2 * stroke)
        text = "\n".join(lines)
        style = dict(font=font, stroke_width=stroke, align="center", spacing=stroke * 2)
        x, y, r, b = measure.multiline_textbbox((0, 0), text, **style)
        w, h = (math.ceil(r - x) + 1) & ~1, (math.ceil(b - y) + 1) & ~1
        if (w <= width * .96 and h <= height * .41) or size <= 8:
            break
        size = max(8, size * 9 // 10)
    if w > width or h > height * .9 or min(w, h) <= 0:
        raise ValueError("单条字幕过长，请在精修中分行或缩短 / Subtitle does not fit")
    sprite = Image.new("LA", (w, h))
    ImageDraw.Draw(sprite).multiline_text((-x, -y), text, fill=(235, 255),
                                          stroke_fill=(16, 255), **style)
    pixels = np.asarray(sprite, dtype=np.uint16)
    alpha = pixels[:, :, 1]
    chroma = (alpha.reshape(h//2, 2, w//2, 2).sum(axis=(1, 3), dtype=np.uint16) + 2) // 4
    left = ((width - w) // 2) & ~1
    top = (height - h - int(height * .065)) & ~1
    return [(left, top, 255-alpha, pixels[:, :, 0]*alpha),
            (left//2, top//2, 255-chroma, 128*chroma)]


class _Burn:
    def __init__(self, rows):
        self.pending = iter(rows)
        self.next = next(self.pending, None)
        self.active = []
        self.body = ""
        self.visible = False

    def draw(self, frame, ms):
        import numpy as np
        while self.next and self.next[0] <= ms:
            self.active.append(self.next)
            self.next = next(self.pending, None)
        self.active = [row for row in self.active if row[1] > ms]
        if not self.active:
            return
        body = "\n".join(row[2] for row in self.active)
        if body != self.body:
            self.layers = _caption(body, frame.width, frame.height)
            self.body = body
        # Decoded frames may still be reference frames for subsequent pictures.
        frame.make_writable()
        for i, plane in enumerate(frame.planes):
            x, y, keep, ink = self.layers[min(i, 1)]
            h, w = keep.shape
            data = np.ndarray((plane.height, plane.width), buffer=plane, dtype=np.uint8,
                              strides=(plane.line_size, 1))
            patch = data[y:y+h, x:x+w]
            patch[:] = (patch * keep + ink + 127) // 255
        self.visible = True


def _subtitles(out, rows, language):
    """Remux timestamped UTF-8 SubRip packets without relying on a subtitle encoder."""
    import av
    srt = "\n\n".join(f"{i}\n{stamp(a).replace('.', ',')} --> {stamp(b).replace('.', ',')}\n{text}"
                      for i, (a, b, text) in enumerate(rows, 1))
    with av.open(io.BytesIO(srt.encode("utf-8")), format="srt") as src:
        track = out.add_stream_from_template(src.streams.subtitles[0])
        iso = {"zh": "chi", "ja": "jpn", "en": "eng", "ko": "kor", "fr": "fre",
               "de": "ger", "es": "spa", "ru": "rus", "it": "ita", "pt": "por"}
        track.metadata.update(title=f"OmniTrans · {language}",
                              language=iso.get(language.split("-")[0], "und"))
        track.disposition = 1
        for packet in src.demux():
            if packet.size:
                packet.stream = track
                yield packet


def _video(src):
    video = next((s for s in src.streams.video if not s.disposition.value & 1024), None)
    if video is None:
        raise ValueError("素材中没有视频画面，请导出外挂字幕 / No video stream. Export subtitles instead.")
    return video


def _convert(source, dest, rows, hard, language, checkpoint, progress):
    import av
    rotation = 0
    if hard:
        with av.open(str(source)) as probe:
            first = next(probe.decode(_video(probe)), None)
            if first is None:
                raise ValueError("无法解码视频 / No decodable video")
            rotation = first.rotation
    options = {} if hard else {"avoid_negative_ts": "disabled"}
    with av.open(str(source)) as src, av.open(str(dest), "w", options=options) as out:
        video = _video(src)
        origin = Fraction(src.start_time or 0, av.time_base)
        duration = (src.duration or 0) / av.time_base
        if duration and rows[0][0] >= duration * 1000:
            raise ValueError("字幕超出视频时长 / Subtitles start after the end of the video")
        copy = {}
        encode_audio = {}
        if hard:
            rate = video.average_rate or video.guessed_rate or Fraction(25)
            target = out.add_stream("libx264", rate=rate, options={"crf": "18", "preset": "veryfast"})
            w, h = video.width, video.height
            if rotation % 180:
                w, h = h, w
            target.width, target.height = w + w % 2, h + h % 2
            target.pix_fmt = "yuv420p"
            target.codec_context.time_base = video.time_base
            if video.sample_aspect_ratio:
                sar = video.sample_aspect_ratio
                target.codec_context.sample_aspect_ratio = 1 / sar if rotation % 180 else sar
            burn = _Burn(rows)
        else:
            copy[video.index] = out.add_stream_from_template(video)
        for audio in src.streams.audio:
            if not hard or audio.codec_context.name == "aac":
                stream = copy[audio.index] = out.add_stream_from_template(audio)
            else:
                stream = encode_audio[audio.index] = out.add_stream("aac", rate=48000)
                stream.layout = "stereo" if audio.channels > 1 else "mono"
                stream.bit_rate = 192000
            if audio.language:
                stream.metadata["language"] = audio.language

        subs = iter(()) if hard else _subtitles(out, rows, language)
        cue = next(subs, None)
        if not hard and cue is None:
            raise ValueError("字幕轨道为空 / No subtitles to mux")
        last_percent = -1
        count = 0
        for packet in src.demux([video, *src.streams.audio]):
            checkpoint()
            index = packet.stream.index
            if index == video.index and packet.size:
                count += 1
                if packet.pts is not None:
                    elapsed = packet.pts * packet.time_base - origin
                    if duration:
                        percent = min(99, int(100 * elapsed / duration))
                        if percent > last_percent:
                            progress(percent)
                            last_percent = percent
                    while cue and cue.pts * cue.time_base <= elapsed:
                        out.mux(cue)
                        cue = next(subs, None)
            if index in copy:
                if not packet.size or packet.pts is None:
                    continue
                offset = round(origin / packet.time_base)
                # MKV has no MP4 edit list. Discard AAC priming packets entirely
                # before time zero so players don't shift video and subtitles.
                if (not hard and index != video.index and packet.duration
                        and packet.pts + packet.duration <= offset):
                    continue
                packet.pts -= offset
                if packet.dts is not None:
                    packet.dts -= offset
                packet.stream = copy[index]
                out.mux(packet)
                continue
            for frame in packet.decode():
                checkpoint()
                if frame.pts is None:
                    raise ValueError("缺少时间戳，无法同步字幕 / Missing timestamps")
                when = frame.pts * frame.time_base - origin
                if index in encode_audio:
                    encoder = encode_audio[index]
                    frame.pts = round(when / frame.time_base)
                else:
                    encoder = target
                    if rotation:
                        frame = av.VideoFrame.from_image(frame.to_image().rotate(rotation, expand=True))
                    frame = frame.reformat(width=target.width, height=target.height, format="yuv420p")
                    frame.time_base = video.time_base
                    frame.pts = round(when / video.time_base)
                    frame.pict_type = 0
                    burn.draw(frame, round(when * 1000))
                for encoded in encoder.encode(frame):
                    out.mux(encoded)
        if not count or (hard and not burn.visible):
            raise ValueError("没有画面与字幕时间匹配 / No frames within the subtitle timeline")
        while cue:
            out.mux(cue)
            cue = next(subs, None)
        for encoder in ([target] if hard else []) + list(encode_audio.values()):
            for encoded in encoder.encode(None):
                out.mux(encoded)


def export_video(source, rows, mode="hard", language="zh", *, checkpoint=lambda: None,
                 progress=lambda percent: None):
    """Publish only a completed file, without replacing any prior result."""
    source = Path(source)
    rows = sorted(rows, key=lambda row: row[0])
    if mode not in ("hard", "soft") or not rows:
        raise ValueError("无效的导出方式或空字幕 / Invalid mode or empty subtitles")
    if any(a < 0 or b <= a or not text.strip() for a, b, text in rows):
        raise ValueError("请检查字幕时间和内容 / Invalid subtitle timing or text")
    if not language or not language.replace("-", "").isalnum():
        raise ValueError("Invalid language")
    extension = ".hard.mp4" if mode == "hard" else ".soft.mkv"
    checkpoint()
    with tempfile.TemporaryDirectory(dir=source.parent, prefix=".omnitrans-") as folder:
        temp = Path(folder) / ("output" + extension)
        _convert(source, temp, rows, mode == "hard", language, checkpoint, progress)
        checkpoint()
        number = 1
        while True:
            suffix = "" if number == 1 else f".{number}"
            dest = source.with_name(f"{source.stem}{suffix}.{language}{extension}")
            try:
                if os.name == "nt":
                    temp.rename(dest)  # Windows rename fails if the target exists.
                else:
                    os.link(temp, dest)
                break
            except FileExistsError:
                number += 1
    progress(100)
    return str(dest)
