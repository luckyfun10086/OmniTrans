"""Page-by-page comic proofing using the exporter's own lettering renderer."""
from copy import deepcopy
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk
from engines import comic_lib as lib
import mt_config


def load_project(manifest, selected=None):
    with open(manifest, encoding="utf-8") as f:
        doc = json.load(f)
    root = Path(doc["src"])
    if selected and mt_config.project_path(selected) != mt_config.project_path(root):
        raise ValueError("清单不属于当前漫画 / Project mismatch")
    if not root.exists() or not doc["pages"]:
        raise ValueError("缺少原图或 OCR 页 / Missing comic or OCR pages")
    for page in doc["pages"]:
        if root.is_dir():
            ok = page["kind"] == "file" and mt_config.is_project_file(root, page["ref"])
        else:
            ok = page["kind"] == "zip" and mt_config.project_path(page["zip"]) == mt_config.project_path(root)
        if not ok:
            raise ValueError("页面与漫画不匹配 / Page outside project")
    return doc


def move_box(box, dx, dy, width, height, resize=False):
    x, y, right, bottom = box
    if resize:
        return [x, y, min(width, max(x+8, right+dx)), min(height, max(y+8, bottom+dy))]
    dx = max(-x, min(width-right, dx))
    dy = max(-y, min(height-bottom, dy))
    return [x+dx, y+dy, right+dx, bottom+dy]


def render(original, regions, translations, language):
    result = original.copy()
    draw = ImageDraw.Draw(result)
    for r in regions:
        lib.paint_region(draw, result, r, translations, language)
    return result


class ComicStudio:
    def __init__(self, app, manifest, selected=None, translations=None, language="zh"):
        self.path = Path(manifest)
        self.saved = load_project(self.path, selected)
        self.doc = deepcopy(self.saved)
        self.version = self.path.stat().st_mtime_ns
        self.pages = self.doc["pages"]
        self.language = language
        self.translations = translations or {}
        self.page = self.index = 0
        self.drag = None
        self.images = []
        self.scales = {}
        self.zoom = 1
        self.after = None
        self.tr = lambda zh, en: zh if app.lang == "zh" else en
        t = self.tr
        w = self.window = tk.Toplevel(app.root)
        w.studio_editor = self
        w.title(t("漫画校对", "Comic proofing")+" · "+Path(self.doc["src"]).name)
        w.geometry("1180x760")
        w.minsize(860,580)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.rowconfigure(1,weight=1)
        w.columnconfigure(0,weight=1)
        toolbar = ttk.Frame(w, padding=9)
        toolbar.grid(row=0,column=0,sticky="ew")
        for delta,label in ((-1,"‹"),(1,"›")):
            ttk.Button(toolbar,text=label,width=3,command=lambda d=delta:self.goto(self.page+d)).pack(side="left")
        self.page_label = tk.StringVar()
        ttk.Label(toolbar,textvariable=self.page_label).pack(side="left",padx=6)
        for label,scale in (("−",0.8),("+",1.25),(t("适应","Fit"),0)):
            ttk.Button(toolbar,text=label,width=4,command=lambda s=scale:self.scale(s)).pack(side="left",padx=2)
        ttk.Button(toolbar,text=t("保存校对","Save edits"),style="Accent.TButton",
                   command=self.save).pack(side="right")
        ttk.Button(toolbar,text=t("导出当前页","Export page"),command=self.export).pack(side="right",padx=5)
        ttk.Button(toolbar,text=t("载入译文","Load JSON"),command=self.import_translation).pack(side="right")
        panes = ttk.Frame(w)
        panes.grid(row=1,column=0,sticky="nsew",padx=9)
        panes.rowconfigure(1,weight=1)
        self.canvases = []
        for i,title in enumerate((t("原图 · 识别框","Original · OCR"), t("译图 · 嵌字位置","Preview · Lettering"))):
            panes.columnconfigure(i,weight=1,uniform="image")
            ttk.Label(panes,text=title).grid(row=0,column=i,pady=(0,4))
            c = tk.Canvas(panes,width=220,height=220,bg="#14252d",highlightthickness=0)
            c.grid(row=1,column=i,sticky="nsew",padx=3)
            self.canvases.append(c)
            c.bind("<Configure>",self.schedule)
            c.bind("<Button-1>",self.press)
            c.bind("<B1-Motion>",self.motion)
            c.bind("<ButtonRelease-1>",self.release)
            c.bind("<MouseWheel>",self.scroll)
            c.bind("<Button-3>",self.mark)
            c.bind("<B3-Motion>",self.pan)
        edit = ttk.Frame(w,padding=9)
        edit.grid(row=2,column=0,sticky="ew")
        self.selector = ttk.Combobox(edit,state="readonly",width=10)
        self.selector.pack(side="left")
        self.selector.bind("<<ComboboxSelected>>",lambda e:self.select(self.selector.current()))
        self.font = tk.IntVar(value=0)
        self.target = tk.StringVar()
        self.visible = tk.BooleanVar()
        for label,cmd in ((t("新增框","Add box"),self.add), (t("还原本页","Reset page"),self.reset)):
            ttk.Button(edit,text=label,command=cmd).pack(side="left",padx=3)
        ttk.Checkbutton(edit,text=t("嵌字","Show"),variable=self.visible,command=self.update).pack(side="left")
        ttk.Label(edit,text=t("字号上限 (0 自动)","Max pt (0 auto)")).pack(side="left",padx=4)
        size = ttk.Spinbox(edit,textvariable=self.font,from_=0,to=200,width=5,command=self.update)
        size.pack(side="left")
        size.bind("<Return>",self.update)
        self.entry = ttk.Entry(edit,textvariable=self.target)
        self.entry.pack(side="left",fill="x",expand=True,padx=6)
        self.entry.bind("<Return>",self.update)
        ttk.Button(edit,text=t("应用","Apply"),command=self.update).pack(side="right")
        self.hint = tk.StringVar()
        ttk.Label(w,textvariable=self.hint,padding=(10,0,10,8)).grid(row=3,column=0,sticky="ew")
        w.bind("<Control-s>",lambda e:self.save())
        try:
            self.goto(0)
        except Exception:
            w.destroy()
            raise

    @property
    def regions(self):
        return self.pages[self.page]["regions"]

    def goto(self,index):
        if not 0 <= index < len(self.pages):
            return
        if hasattr(self,"original") and not self.update(redraw=False):
            return
        try:
            self.original = lib.load_page_image(self.pages[index])
        finally:
            lib.close_zips()
        self.page = index
        self.page_label.set(f"{index+1} / {len(self.pages)}")
        self.zoom = 1
        for canvas in self.canvases:
            canvas.xview_moveto(0)
            canvas.yview_moveto(0)
        self.select(0,commit=False)

    def select(self,index,commit=True):
        if commit and not self.update(redraw=False):
            return
        self.index = index
        self.selector["values"] = [f"# {i+1}" for i in range(len(self.regions))]
        if self.regions:
            self.selector.current(index)
            region = self.regions[index]
            self.font.set(region.get("font_size",0))
            self.target.set(lib.region_translation(region, self.translations, self.language))
            self.visible.set(not region.get("hidden",False))
            self.hint.set(self.tr("左图拖动识别框，右图移动译文。拖右下角缩放，右键拖动画布。原文  ",
                                  "Drag boxes or their lower-right handle. Right-drag to pan. Source  ")
                          +region["text"].replace("\n"," ")[:42])
        else:
            self.selector.set("")
            self.target.set("")
            self.hint.set(self.tr("本页没有识别框，可新增。","No regions. Add a box to start."))
        self.initial = (self.font.get(),self.target.get(),self.visible.get())
        self.schedule()

    def update(self,event=None,redraw=True):
        if not self.regions:
            return True
        try:
            values = (self.font.get(),self.target.get(),self.visible.get())
            if not 0 <= values[0] <= 200:
                raise ValueError
        except (tk.TclError, ValueError):
            self.hint.set(self.tr("字号范围为 0 到 200","Font size must be between 0 and 200"))
            return False
        if values != self.initial:
            region = self.regions[self.index]
            region.update(font_size=values[0], hidden=not values[2], manual=True)
            if values[1] != self.initial[1]:
                code = lib.language_key(self.language)
                previous = region.pop("translation_language", code)
                old = region.pop("translation", "")
                if previous != code and old:
                    region.setdefault("other_translations", {})[previous] = old
                region.get("other_translations", {}).pop(code, None)
                if values[1].strip():
                    region.update(translation=values[1], translation_language=code)
            self.initial = values
            if redraw:
                self.schedule()
        return True

    def scale(self,factor):
        self.zoom = max(1,min(6,self.zoom*factor)) if factor else 1
        self.schedule()

    def scroll(self,event):
        for c in self.canvases:
            c.yview_scroll(-1 if event.delta>0 else 1,"units")

    def mark(self,event):
        for c in self.canvases:
            c.scan_mark(event.x,event.y)

    def pan(self,event):
        for c in self.canvases:
            c.scan_dragto(event.x,event.y,gain=1)

    def schedule(self,event=None):
        if self.after:
            self.window.after_cancel(self.after)
        self.after = self.window.after(35,self.paint)

    def paint(self):
        self.after = None
        try:
            result = render(self.original,self.regions,self.translations,self.language)
        except OSError as exc:
            self.hint.set(str(exc))
            result = self.original
        self.images.clear()
        for i,(canvas,image) in enumerate(zip(self.canvases,(self.original,result))):
            w,h = canvas.winfo_width(),canvas.winfo_height()
            scale = min(w/image.width,h/image.height)*self.zoom
            size = (max(1,round(image.width*scale)),max(1,round(image.height*scale)))
            ox,oy = max(0,(w-size[0])//2),max(0,(h-size[1])//2)
            self.scales[canvas] = (scale,ox,oy)
            photo = ImageTk.PhotoImage(image.resize(size,Image.Resampling.BILINEAR),master=canvas)
            self.images.append(photo)
            canvas.delete("all")
            canvas.config(scrollregion=(0,0,max(w,size[0]),max(h,size[1])))
            canvas.create_image(ox,oy,image=photo,anchor="nw")
            for j,r in enumerate(self.regions):
                box = r["box"] if i==0 else r.get("text_box",r["box"])
                x1,y1,x2,y2 = self.coords(canvas,box)
                active = j == self.index
                canvas.create_rectangle(x1,y1,x2,y2,outline="#ffad42" if active else "#18baad",width=2 if active else 1)
                if active:
                    canvas.create_rectangle(x2-5,y2-5,x2+5,y2+5,fill="#ffad42",outline="")

    def coords(self,canvas,box):
        s,ox,oy = self.scales[canvas]
        return [v*s+(ox if i%2==0 else oy) for i,v in enumerate(box)]

    def press(self,event):
        c = event.widget
        if c not in self.scales or not self.update():
            return
        x,y = c.canvasx(0)+event.x,c.canvasy(0)+event.y
        key = "box" if c==self.canvases[0] else "text_box"
        for i in reversed(range(len(self.regions))):
            r = self.regions[i]
            box = r.get(key,r["box"])
            a,b,d,e = self.coords(c,box)
            resize = abs(x-d)<9 and abs(y-e)<9
            if resize or a<=x<=d and b<=y<=e:
                self.select(i)
                self.drag = (key,x,y,list(box),resize)
                return

    def motion(self,event):
        if self.drag:
            key,x,y,box,resize = self.drag
            c = event.widget
            s = self.scales[c][0]
            result = move_box(box,round((c.canvasx(0)+event.x-x)/s),round((c.canvasy(0)+event.y-y)/s),
                              *self.original.size,resize=resize)
            region = self.regions[self.index]
            region[key] = result
            region["manual"] = True
            c.delete("guide")
            c.create_rectangle(*self.coords(c,result),outline="#ffd65c",width=3,tags="guide")

    def release(self,event):
        if self.drag:
            self.drag = None
            self.schedule()

    def add(self):
        if self.update():
            w,h = self.original.size
            self.regions.append({"box":[w//3,h//3,w*2//3,h//2],"text":"","manual":True})
            self.select(len(self.regions)-1,commit=False)
            self.entry.focus_set()

    def reset(self):
        self.pages[self.page] = deepcopy(self.saved["pages"][self.page])
        self.select(0,commit=False)

    def import_translation(self):
        path = filedialog.askopenfilename(parent=self.window,filetypes=[("JSON","*.json")])
        if path and self.update():
            self.translations = mt_config.load_loose_json(path)
            self.select(self.index,commit=False)

    def save(self):
        if not self.update():
            return
        if self.version != self.path.stat().st_mtime_ns:
            messagebox.showerror("OmniTrans",self.tr("文件已在其他窗口更新，请重新打开。","File changed. Please reopen."),parent=self.window)
            return
        mt_config.dump_json_atomic(str(self.path), self.doc, indent=1)
        self.version = self.path.stat().st_mtime_ns
        self.saved = deepcopy(self.doc)
        self.hint.set(self.tr("校对已保存 · ","Saved · ")+str(self.path))

    def export(self):
        if not self.update():
            return
        path = filedialog.asksaveasfilename(parent=self.window,defaultextension=".png",
                   filetypes=[("PNG","*.png")],initialfile=f"page-{self.page+1}.png")
        if path:
            try:
                result = render(self.original,self.regions,self.translations,self.language)
                with open(path,"xb") as f:
                    result.save(f,"PNG")
                self.hint.set(path)
            except OSError as exc:
                self.hint.set(str(exc))

    def close(self):
        if (not self.update() or self.saved != self.doc) and not messagebox.askyesno(
                "OmniTrans",self.tr("放弃尚未保存的校对？","Discard unsaved changes?"),parent=self.window):
            return
        if self.after:
            self.window.after_cancel(self.after)
        self.window.destroy()
