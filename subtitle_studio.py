"""Cue-level editing, playback and non-destructive subtitle export."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import wave

from PIL import ImageTk
from subtitle_cues import Cue, export_cues, load_cues, milliseconds, stamp, timeline
from video_export import export_video
import mt_config


def _open_segment(container, stream, start):
    if start > 0:
        container.seek(max(0, (container.start_time or 0) + start * 1000), backward=True)
    origin = (container.start_time or 0) / 1000
    for frame in container.decode(stream):
        if frame.pts is not None:
            yield round(frame.time * 1000 - origin), frame


def frames(path, start, end, size):
    """Seek to a keyframe and decode only the requested interval, at most 20 fps."""
    import av
    with av.open(str(path)) as container:
        if not container.streams.video:
            return
        stream = container.streams.video[0]
        scale = min(size[0] / stream.width, size[1] / stream.height)
        w, h = max(1, round(stream.width * scale)), max(1, round(stream.height * scale))
        next_time = start
        previous = None
        for ms, frame in _open_segment(container, stream, start):
            if ms < start:
                previous = frame
                continue
            if previous is not None and ms > start:
                yield start, previous.reformat(width=w, height=h, format="rgb24").to_image()
                next_time += 50
            previous = None
            if ms >= end:
                return
            if ms >= next_time:
                yield ms, frame.reformat(width=w, height=h, format="rgb24").to_image()
                next_time = ms + 50
        if previous is not None:
            yield start, previous.reformat(width=w, height=h, format="rgb24").to_image()


def audio_clip(path, start, end):
    """Decode the selected interval into a mono WAV for Windows playback."""
    import av
    rate = 24000
    pcm = bytearray((end - start) * 2 * (rate // 1000))
    with av.open(str(path)) as container:
        if not container.streams.audio:
            return None
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        origin = (container.start_time or 0) / 1_000_000
        def put(part):
            offset = round((part.time - origin - start / 1000) * rate)
            first, last = max(0, -offset), min(part.samples, len(pcm) // 2 - offset)
            if last > first:
                data = bytes(part.planes[0])
                pcm[(offset + first)*2:(offset + last)*2] = data[first*2:last*2]
        for ms, frame in _open_segment(container, stream, start):
            if ms >= end + 100:
                break
            for part in resampler.resample(frame):
                put(part)
        for part in resampler.resample(None):
            put(part)
    wav = BytesIO()
    with wave.open(wav, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes(pcm)
    return wav.getvalue()


class Preview:
    def __init__(self, canvas, on_error, on_time):
        self.canvas, self.error, self.tick = canvas, on_error, on_time
        self.stop_event = threading.Event()
        self.events = queue.Queue()
        self.sound = None
        self.canvas.after(30, self.poll)

    def stop(self):
        self.stop_event.set()
        if self.sound is not None and sys.platform == "win32":
            import winsound
            winsound.PlaySound(None, 0)
        self.sound = None

    def play(self, path, start, end, still=False):
        self.stop()
        if not path:
            return
        token = self.stop_event = threading.Event()
        size = (max(120, self.canvas.winfo_width()), max(90, self.canvas.winfo_height()))
        def decode():
            try:
                # Bound audio memory for long selections without truncating playback.
                for pos in range(start, end, 30000):
                    if token.is_set():
                        return
                    limit = min(end, pos + 30000)
                    sound = None if still else audio_clip(path, pos, limit)
                    video = frames(path, pos, limit, size)
                    first = next(video, None)
                    if token.is_set():
                        video.close()
                        return
                    if sound:
                        self.events.put((token, "sound", sound))
                    began = time.monotonic()
                    if first:
                        self.events.put((token, "image", first))
                    if still:
                        video.close()
                        return
                    for ms, image in video:
                        if token.wait(max(0, (ms-pos)/1000 - (time.monotonic()-began))):
                            return
                        self.events.put((token, "image", (ms, image)))
                    while not token.is_set():
                        now = pos + int((time.monotonic()-began)*1000)
                        if now >= limit:
                            break
                        self.events.put((token, "time", now))
                        token.wait(0.06)
            except Exception as exc:
                self.events.put((token, "error", str(exc)))
        threading.Thread(target=decode, daemon=True).start()

    def poll(self):
        while not self.events.empty():
            token, kind, value = self.events.get()
            if token.is_set():
                continue
            if kind == "image":
                ms, image = value
                self.photo = ImageTk.PhotoImage(image, master=self.canvas)
                self.canvas.delete("all")
                self.canvas.create_image(self.canvas.winfo_width()/2, self.canvas.winfo_height()/2,
                                         image=self.photo)
                self.tick(ms)
            elif kind == "sound" and sys.platform == "win32":
                import winsound
                def play_sound(data=value, current=token):
                    try:
                        if not current.is_set():
                            winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
                    except RuntimeError as exc:
                        self.events.put((current, "error", str(exc)))
                self.sound = threading.Thread(target=play_sound, daemon=True)
                self.sound.start()
            elif kind == "time":
                self.tick(value)
            elif kind == "error":
                self.error(value)
        if self.canvas.winfo_exists():
            self.canvas.after(30, self.poll)


class SubtitleStudio:
    def __init__(self, app, path, media=None, translations=None, project=None):
        self.cues = load_cues(path, translations)
        self.path, self.media = Path(path), media
        self.index = 0
        self.dirty = False
        self.project = project
        self.tr = lambda zh, en: zh if app.lang == "zh" else en
        t = self.tr
        w = self.window = tk.Toplevel(app.root)
        w.studio_editor = self
        w.title(t("字幕精修", "Subtitle studio") + " · " + self.path.name)
        w.geometry("1100x700")
        w.minsize(830, 580)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.columnconfigure(0, weight=1)
        w.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(w, padding=10)
        toolbar.grid(row=0, column=0, sticky="ew")
        ttk.Button(toolbar, text=t("关联音视频", "Link media"), command=self.link).pack(side="left")
        ttk.Button(toolbar, text=t("载入译文", "Load translations"), command=self.import_translation).pack(side="left", padx=6)
        self.mode = ttk.Combobox(toolbar, values=[t("双语", "Bilingual"), t("译文", "Translation"),
                                                 t("原文", "Original")], width=12, state="readonly")
        self.mode.current(0)
        self.stop_export = None
        self.export_btn = ttk.Button(toolbar, text=t("导出", "Export"), command=self.export,
                                     style="Accent.TButton")
        self.export_btn.pack(side="right")
        self.export_mode = ttk.Combobox(toolbar, width=20, state="readonly",
            values=[app.T("video_" + k) for k in ("hard", "soft", "external")])
        self.export_mode.pack(side="right", padx=(0,8))
        self._media_options()
        self.mode.pack(side="right", padx=8)
        body = ttk.Panedwindow(w, orient="horizontal")
        body.grid(row=1, column=0, sticky="nsew", padx=10)
        left, right = ttk.Frame(body), ttk.Frame(body)
        body.add(left, weight=1)
        body.add(right, weight=1)
        self.tree = ttk.Treeview(left, show="headings", columns=("time","source","target"),
                                 selectmode="browse", height=12)
        for col, title, width in (("time",t("开始","Start"),100),("source",t("原文","Source"),130),
                                  ("target",t("译文","Translation"),130)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, minwidth=60)
        bar = ttk.Scrollbar(left, command=self.tree.yview)
        self.tree.config(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        for i in range(len(self.cues)):
            self.row(i)
        self.canvas = tk.Canvas(right, bg="#10212a", height=165, width=300, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=(6,0))
        self.position = tk.StringVar()
        self.preview = Preview(self.canvas, self.fail, lambda ms: self.position.set(stamp(ms)))
        controls = ttk.Frame(right, padding=(6,5))
        controls.pack(fill="x")
        ttk.Button(controls, text=t("▶ 试听本句", "▶ Play cue"), command=self.listen).pack(side="left")
        ttk.Button(controls, text=t("停止", "Stop"), command=self.preview.stop).pack(side="left", padx=4)
        ttk.Label(controls, textvariable=self.position).pack(side="right")
        self.start, self.end = tk.StringVar(), tk.StringVar()
        times = ttk.Frame(right, padding=(6,2))
        times.pack(fill="x")
        for title, var in ((t("入点","In"), self.start), (t("出点","Out"), self.end)):
            ttk.Label(times, text=title).pack(side="left")
            ttk.Entry(times, textvariable=var, width=15).pack(side="left", padx=(4,10))
        step = ttk.Frame(right, padding=(6,2))
        step.pack(fill="x")
        for n in (-100,100):
            ttk.Button(step, text=f"{n:+} ms", command=lambda delta=n:self.shift(delta)).pack(side="left",padx=2)
        ttk.Button(step, text=t("应用修改", "Apply"), command=self.commit).pack(side="right")
        self.fields = []
        for label in (t("原文", "Source"),t("译文","Translation")):
            ttk.Label(right,text=label).pack(anchor="w",padx=6)
            field = tk.Text(right, width=35, height=3, wrap="word", font=app.lang_font,
                            bg=app.pal["surface"], fg=app.pal["fg"], insertbackground=app.pal["fg"])
            field.pack(fill="x", padx=6, pady=(0,4))
            self.fields.append(field)
        self.status = tk.StringVar()
        ttk.Label(w,textvariable=self.status,padding=8).grid(row=2,column=0,sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.tree.bind("<Double-1>", lambda e:self.listen())
        w.bind("<Control-Return>",lambda e:self.listen())
        w.bind("<Control-s>",lambda e:self.export())
        self.show(0)

    def row(self, i):
        c = self.cues[i]
        values = (stamp(c.start), c.source.replace("\n"," "), c.target.replace("\n"," "))
        if self.tree.exists(str(i)):
            self.tree.item(str(i), values=values)
        else:
            self.tree.insert("", "end", iid=str(i), values=values)

    def fail(self, msg):
        self.status.set(str(msg))

    def commit(self):
        try:
            cue = Cue(milliseconds(self.start.get()), milliseconds(self.end.get()),
                      *(f.get("1.0","end-1c").strip() for f in self.fields))
            cue.validate()
        except ValueError as exc:
            self.fail(exc)
            return False
        if cue != self.cues[self.index]:
            self.cues[self.index] = cue
            self.dirty = True
            self.row(self.index)
        self.status.set(f"{self.index+1} / {len(self.cues)}  ·  {self.media or self.path}")
        return True

    def show(self, i):
        self.index = i
        cue = self.cues[i]
        self.tree.selection_set(str(i))
        self.tree.see(str(i))
        self.start.set(stamp(cue.start))
        self.end.set(stamp(cue.end))
        for field, value in zip(self.fields, (cue.source,cue.target)):
            field.delete("1.0","end")
            field.insert("1.0",value)
        self.position.set(stamp(cue.start))
        self.status.set(f"{i+1} / {len(self.cues)}  ·  {self.media or self.path}")
        self.preview.play(self.media, cue.start, cue.end, still=True)

    def select(self, event=None):
        selected = self.tree.selection()
        if selected and int(selected[0]) != self.index:
            if self.commit():
                self.show(int(selected[0]))
            else:
                self.tree.selection_set(str(self.index))

    def shift(self, delta):
        if self.commit():
            cue = self.cues[self.index]
            delta = max(delta, -cue.start)
            self.start.set(stamp(cue.start+delta))
            self.end.set(stamp(cue.end+delta))
            self.commit()
            self.show(self.index)

    def link(self):
        path = filedialog.askopenfilename(parent=self.window, filetypes=[
            (self.tr("音视频","Media"), " ".join("*"+e for e in mt_config._MEDIA_EXTS))])
        if path and self.commit():
            self.media = path
            self._media_options()
            self.canvas.delete("all")
            self.show(self.index)

    def listen(self):
        if not self.media:
            self.link()
        if self.media and self.commit():
            cue = self.cues[self.index]
            self.preview.play(self.media, cue.start, cue.end)

    def import_translation(self):
        path = filedialog.askopenfilename(parent=self.window, filetypes=[("JSON","*.json")])
        if not path or not self.commit():
            return
        try:
            values = mt_config.load_loose_json(path)
            for i,cue in enumerate(self.cues):
                if not cue.target and isinstance(values.get(cue.source), str):
                    cue.target = values[cue.source]
                    self.dirty = True
                    self.row(i)
            self.show(self.index)
        except Exception as exc:
            self.fail(exc)

    def _media_options(self):
        video = self.media and Path(self.media).suffix.lower() in mt_config.VIDEO_EXTS
        self.export_mode.current(0 if video else 2)
        self.export_mode.configure(state="readonly" if video else "disabled")

    def _video(self, mode, rows):
        media = self.media
        self.preview.stop()
        stop = self.stop_export = threading.Event()
        events = queue.Queue()
        self.export_btn.configure(text=self.tr("取消", "Cancel"))
        self.status.set(self.tr("正在导出…", "Exporting…"))

        def checkpoint():
            if stop.is_set():
                raise InterruptedError()

        def run():
            try:
                output = export_video(media, rows, mode, "edited", checkpoint=checkpoint,
                                      progress=lambda pct: events.put(("progress", pct)))
                events.put(("done", output))
            except InterruptedError:
                events.put(("cancel", self.tr("已取消", "Cancelled")))
            except Exception as exc:
                events.put(("error", str(exc)))

        def poll():
            while not events.empty():
                event, value = events.get()
                if event == "progress":
                    self.status.set(self.tr("正在导出", "Exporting") + f"  {value}%")
                    continue
                self.stop_export = None
                self.export_btn.configure(text=self.tr("导出", "Export"))
                self.status.set(value)
                if event == "done":
                    messagebox.showinfo(self.tr("导出完成", "Export complete"), value, parent=self.window)
                elif event == "error":
                    messagebox.showerror(self.tr("导出失败", "Export failed"), value, parent=self.window)
                return
            self.window.after(80, poll)

        threading.Thread(target=run, daemon=True).start()
        self.window.after(80, poll)

    def export(self):
        if self.stop_export is not None:
            self.stop_export.set()
            return
        if not self.commit():
            return
        content = ("both","target","source")[self.mode.current()]
        mode = ("hard", "soft", "external")[self.export_mode.current()]
        if mode != "external":
            try:
                self._video(mode, list(timeline(self.cues, content)))
            except ValueError as exc:
                self.fail(exc)
            return
        path = filedialog.asksaveasfilename(parent=self.window, initialdir=str(self.path.parent),
                  initialfile=self.path.stem+".edited.srt", defaultextension=".srt",
                  filetypes=[("SubRip","*.srt"),("WebVTT","*.vtt")])
        if path:
            try:
                export_cues(path, self.cues, content)
                self.status.set(path)
                self.dirty = False
            except FileExistsError:
                self.fail(self.tr("文件已存在，请另选文件名。","Choose a new filename."))
            except Exception as exc:
                self.fail(exc)

    def close(self):
        if self.stop_export is not None:
            if messagebox.askyesno("OmniTrans", self.tr("取消当前视频导出？", "Cancel video export?"),
                                   parent=self.window):
                self.stop_export.set()
            return
        if self.commit() and not self.dirty or messagebox.askyesno(
                "OmniTrans",self.tr("修改尚未另存为可编辑字幕，确定关闭？","Close without saving editable subtitles?"),parent=self.window):
            self.preview.stop()
            self.window.destroy()
