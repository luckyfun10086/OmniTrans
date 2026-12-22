"""Persistent, serial job queue. Credentials are never serialized."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

import mt_config


class Gate:
    """Cooperative pause at engine boundaries and between translation batches."""
    def __init__(self):
        self.cancel = threading.Event()
        self.running = threading.Event()
        self.running.set()

    def is_set(self):
        self.running.wait()
        return self.cancel.is_set()

    def stop(self):
        self.cancel.set()
        self.running.set()


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.rows = []
        if self.path.is_file():
            with self.path.open(encoding="utf-8") as f:
                saved = json.load(f)
            for job in saved:
                if not re.fullmatch("[0-9a-f]{32}", job["id"]):
                    raise ValueError("Invalid job ID")
                if job["status"] in ("working", "paused"):
                    job["status"] = "waiting"
                self.rows.append(job)

    def add(self, paths, sl, tl, export, video_mode="hard"):
        for path in paths:
            self.rows.append(dict(id=uuid4().hex, src=os.path.abspath(path), sl=sl, tl=tl,
                                  export=bool(export), video_mode=video_mode, status="waiting", attempts=0, output="",
                                  error="", time=time.strftime("%m-%d %H:%M")))
        self.save()

    def save(self):
        mt_config.dump_json_atomic(str(self.path), self.rows, indent=2)

    def next(self):
        return next((j for j in self.rows if j["status"] == "waiting"), None)

    def retry(self, ids):
        for row in self.rows:
            if row["id"] in ids and row["status"] in ("failed", "cancelled"):
                row.update(status="waiting", error="")
        self.save()


class TaskCenter:
    def __init__(self, app, page):
        self.app, self.page = app, page
        self.active = None
        self.gate = None
        self.hold = False
        path = Path(mt_config.base_dir())/"mt_tasks.json"
        try:
            self.journal = Journal(path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            app.log(f"Queue · {exc}")
            self.journal = Journal(path.with_name("mt_tasks_recovered.json"))
        toolbar = ttk.Frame(page)
        toolbar.pack(fill="x", pady=(0,6))
        self.export = tk.BooleanVar(value=False)
        self.hint = tk.StringVar()
        self.add_btn = app._button(toolbar, "queue_files", self.pick)
        self.add_btn.pack(side="left")
        app._button(toolbar,"pick_folder",self.folder).pack(side="left",padx=6)
        ck = ttk.Checkbutton(toolbar,text=app.T("queue_export"),variable=self.export)
        app.text_widgets.append((ck,"queue_export"))
        ck.pack(side="right")
        self.video_mode, self.video_buttons = app._video_modes(page)
        actions = ttk.Frame(page)
        actions.pack(side="bottom",fill="x",pady=(6,2))
        self.start_btn = app._button(actions, "queue_start", self.start,style="Accent.TButton")
        self.pause_btn = app._button(actions,"queue_pause",self.pause)
        self.retry_btn = app._button(actions,"queue_retry",self.retry)
        for btn in (self.start_btn,self.pause_btn,self.retry_btn):
            btn.pack(side="left",padx=(0,6))
        app._button(actions,"queue_remove",self.remove).pack(side="right")
        ttk.Label(page,textvariable=self.hint,style="Hint.TLabel").pack(side="bottom",fill="x")
        panel = ttk.Frame(page)
        panel.pack(fill="both",expand=True)
        self.tree = ttk.Treeview(panel,columns=("name","lang","state","attempts","time"),
                                 show="headings",height=6,selectmode="extended")
        y = ttk.Scrollbar(panel,command=self.tree.yview)
        y.pack(side="right",fill="y")
        self.tree.configure(yscrollcommand=y.set)
        self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",lambda e:self.details())
        self.tree.bind("<Double-1>",lambda e:self.open_output())
        self.render()

    def render(self):
        t = self.app.T
        for key, width, label in (("name",180,"queue_source"), ("lang",95,"queue_language"),
                                  ("state",100,"state"),("attempts",54,"queue_attempts"),
                                  ("time",92,"queue_time")):
            self.tree.column(key,width=width,minwidth=45)
            self.tree.heading(key,text=t(label))
        for j in self.journal.rows:
            values = (Path(j["src"]).name, j["sl"]+" → "+j["tl"],t("job_"+j["status"]),
                      j["attempts"],j["time"])
            if self.tree.exists(j["id"]):
                self.tree.item(j["id"],values=values)
            else:
                self.tree.insert("",0,iid=j["id"],values=values)
        self.pause_btn.configure(text=t("queue_resume" if self.hold else "queue_pause"))
        self.start_btn.state(["disabled" if self.active else "!disabled"])
        self.pause_btn.state(["!disabled" if self.active else "disabled"])
        self.details()

    def selected(self):
        ids = self.tree.selection()
        return [j for j in self.journal.rows if j["id"] in ids]

    def details(self):
        rows = self.selected()
        self.hint.set((rows[0]["error"] or rows[0]["output"] or rows[0]["src"]) if rows
                      else self.app.T("queue_tip"))

    def open_output(self):
        for j in self.selected()[:1]:
            if j["error"]:
                messagebox.showinfo(self.app.T("tab_tasks"),j["error"],parent=self.app.root)
            elif j["output"] and os.path.isfile(j["output"]):
                os.startfile(os.path.dirname(j["output"]))

    def add(self, paths):
        if paths:
            self.journal.add(paths,*self.app._languages(),self.export.get(),self.video_mode.get())
            self.render()

    def pick(self):
        self.add(filedialog.askopenfilenames(parent=self.app.root,
                 filetypes=[("Files","*.json *.srt *.ass *.ssa *.vtt *.cbz *.exe "+
                             " ".join("*"+ext for ext in mt_config._MEDIA_EXTS)),("All","*.*")]))

    def folder(self):
        folder = filedialog.askdirectory(parent=self.app.root)
        if folder:
            self.add([folder])

    def remove(self):
        for row in self.selected():
            if row is not self.active:
                self.journal.rows.remove(row)
                self.tree.delete(row["id"])
        self.journal.save()
        self.render()

    def retry(self):
        ids = self.tree.selection() or [j["id"] for j in self.journal.rows if j["status"]=="failed"]
        self.journal.retry(ids)
        self.render()
        if not self.active:
            self.start()

    def start(self):
        if self.app.task or self.active:
            self.hint.set(self.app.T("busy"))
            return
        job = self.journal.next()
        if not job:
            self.hint.set(self.app.T("queue_no_work"))
            return
        self.hold = False
        self.gate = Gate()
        self.active = job
        job.update(status="working",attempts=job["attempts"]+1,error="")
        self.journal.save()
        self.render()
        self.tree.see(job["id"])
        self.app.cancel.clear()
        self.app.barvar.set(0)
        self.app._set_stage("stage_clean")
        self.app.run_queued(dict(job),self.gate)

    def pause(self):
        if not self.active:
            return
        self.hold = not self.hold
        if self.hold:
            self.gate.running.clear()
        else:
            self.gate.running.set()
        self.active["status"] = "paused" if self.hold else "working"
        self.journal.save()
        self.render()
        if self.hold:
            self.hint.set(self.app.T("pause_tip"))

    def cancel(self):
        if self.active:
            self.gate.stop()

    def finish(self, status, output, error):
        job = self.active
        if not job:
            return
        job.update(status=status,output=output,error=error,time=time.strftime("%m-%d %H:%M"))
        self.journal.save()
        self.app.task = None
        self.active = None
        self.app._update_actions()
        self.app.log(f"[{self.app.T('job_'+status)}] {job['src']}  {error or output}")
        self.render()
        self.app._set_stage({"done":"done_stage", "failed":"error", "cancelled":"cancelled"}[status])
        if status=="done":
            self.app.barvar.set(100)
        if status!="cancelled" and not self.hold and self.journal.next():
            self.page.after(40,self.start)
        else:
            self.hold = False
            self.render()
