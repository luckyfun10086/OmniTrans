import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest import main, TestCase
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines import comic_apply, comic_extract
import comic_studio as cs
import mt_config
import mt_gui


class ComicTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "Book"
        folder.mkdir()
        self.source = folder / "p1.png"
        page = Image.new("RGB", (400,600), "white")
        ImageDraw.Draw(page).text((55,80),"HELLO",font=cs.lib.find_font(28),fill="black")
        page.save(self.source)
        self.manifest = self.root/"Book_comic.json"
        self.translation = self.root/"Book_extracted_translated.json"
        self.translation.write_text('{"HELLO": "你好"}',encoding="utf-8")
        data = {"src":str(folder),"pages":[{"kind":"file","ref":str(self.source),
                "fmt":"png","regions":[{"box":[40,50,183,145],"text":"HELLO"}]}]}
        self.manifest.write_text(json.dumps(data),encoding="utf-8")
        p = patch.object(mt_config,"base_dir",return_value=tmp.name)
        p.start()
        self.addCleanup(p.stop)

    def test_geometry(self):
        self.assertEqual(cs.move_box([10,10,40,30],-40,80,50,50),[0,30,30,50])
        self.assertEqual(cs.move_box([10,10,40,30],50,-60,50,50,True),[10,10,50,18])
        with self.assertRaisesRegex(ValueError,"mismatch"):
            cs.load_project(self.manifest,self.root)

    def test_preserve_manifest_and_neighbouring_volume(self):
        original = self.manifest.read_bytes()
        folder = self.source.parent
        pages = json.loads(original)["pages"]
        pages[0]["regions"][0]["box"][0] += 2
        with patch.object(sys,"argv",["comic_extract",str(folder)]), \
                patch.object(comic_extract,"extract",return_value=({"HELLO":""},pages)):
            comic_extract.main()
        backups = list(self.root.glob("Book_comic.json.*.bak"))
        self.assertEqual([p.read_bytes() for p in backups], [original])
        sibling = self.root/"Book.en"
        sibling.mkdir()
        (sibling/"p1.png").write_bytes(b"queued source")
        with patch.object(sys,"argv",["comic_apply",str(folder),str(self.translation),"--target-language","en"]):
            comic_apply.main()
        self.assertTrue((self.root/"Book.2.en"/"p1.png").is_file())
        self.assertEqual((sibling/"p1.png").read_bytes(),b"queued source")

    def test_font_only_edit_follows_import_and_missing_font_never_erases_text(self):
        root = mt_gui.tk.Tk()
        self.addCleanup(root.destroy)
        app = mt_gui.App(root)
        editor = cs.ComicStudio(app, self.manifest, translations={"HELLO":"你好"})
        editor.font.set(20)
        editor.update()
        r = editor.regions[0]
        self.assertNotIn("translation", r)
        self.assertEqual(cs.lib.region_translation(r, {"HELLO":"早上好"}, "zh"), "早上好")
        with patch.object(cs.messagebox, "askyesno", return_value=False):
            app.request_close()
            self.assertTrue(editor.window.winfo_exists())
        output = self.root/"missing.png"
        with patch.object(cs.lib,"find_font",return_value=None), \
                patch.object(cs.filedialog,"asksaveasfilename",return_value=str(output)):
            editor.paint()
            editor.export()
            self.assertIn("MT_FONT",editor.hint.get())
            self.assertFalse(output.exists())
        editor.save()
        editor.close()

    def test_drag_resize_preview_and_export_match(self):
        original = self.source.read_bytes()
        root = mt_gui.tk.Tk()
        self.addCleanup(root.destroy)
        app = mt_gui.App(root)
        app.game_engine = "comic"
        app.game_path = str(self.source.parent)
        app.src_file = str(self.root/"Book_extracted.json")
        app.out_file = str(self.translation)
        with patch.object(mt_gui.messagebox,"showerror") as errors:
            app.comic_edit_btn.invoke()
            errors.assert_not_called()
        editor = app.comic_studio
        root.update()
        editor.paint()
        def drag(view, x,y,dx,dy):
            c = editor.canvases[view]
            a,b = editor.coords(c,[x,y])
            s = editor.scales[c][0]
            editor.press(SimpleNamespace(widget=c,x=a,y=b))
            editor.motion(SimpleNamespace(widget=c,x=a+s*dx,y=b+s*dy))
            editor.release(None)
        drag(0,183,145,30,10)
        drag(1,90,100,45,90)
        editor.font.set(18)
        editor.target.set("早上好")
        editor.update()
        editor.paint()
        editor.save()
        doc = cs.load_project(self.manifest)
        r = doc["pages"][0]["regions"][0]
        self.assertEqual(r["box"],[40,50,213,155])
        self.assertEqual(r["text_box"],[85,140,258,245])
        self.assertEqual((r["font_size"],r["translation"]),(18,"早上好"))
        self.assertEqual(cs.lib.region_translation(r, {"HELLO":"Hi"}, "en"), "Hi")
        out = self.root/"preview.png"
        with patch.object(cs.filedialog,"asksaveasfilename",return_value=str(out)):
            editor.export()
        with patch.object(sys,"argv",["comic_apply",app.game_path,app.out_file]):
            comic_apply.main()
        with Image.open(out) as a, Image.open(self.root/"Book.zh"/"p1.png") as b:
            self.assertIsNone(ImageChops.difference(a,b).getbbox())
            self.assertLess(a.crop(r["text_box"]).convert("L").getextrema()[0],100)
        self.assertEqual(original,self.source.read_bytes())
        editor.close()


if __name__=="__main__":
    main(verbosity=2)
