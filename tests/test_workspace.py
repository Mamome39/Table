"""Two real servers (two machines) that hand each other the downloaded workspace."""
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import unittest
import urllib.error
import urllib.request
import zipfile

from test_paper_wall import BODY, ROOT, Base, Server, make_docx, make_pdf, settled

import workspace

PAPER = [BODY[i * 90:i * 90 + 90] for i in range(7)]  # enough text for a summary


def read(path):
    return pathlib.Path(path).read_bytes()


class Two(Base):
    def setUp(self):
        super().setUp()
        self.a = self.srv
        self.b = Server(self.p("data-b"), self.p("ask.py"))
        self.b.start()

    def tearDown(self):
        self.b.stop()
        super().tearDown()

    def download(self, s):
        if s.docs():
            s.wait(settled)
        url = s.api("POST", "/api/export", {})["url"]
        status, headers, data = s.raw("GET", url)
        self.assertEqual((status, headers["Content-Type"]), (200, "application/zip"))
        self.assertEqual(s.raw("GET", url)[0], 404)  # no second copy stays behind
        return data

    def restore(self, s, data, expect=200, **headers):
        req = urllib.request.Request(f"http://127.0.0.1:{s.port}/api/import", data,
                                     {"Content-Type": "application/zip", **headers}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                status, out = r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                status, out = e.code, json.load(e)
        self.assertEqual(status, expect, out)
        if s.docs():
            s.wait(settled)
        return out

    def view(self, s):
        return {n: {k: d[k] for k in ("id", "title", "pos", "hidden", "points", "clips", "pages")} | {"tldr": d["summary"]["tldr"]}
                for n, d in s.docs().items()}

    def same(self):
        self.maxDiff = None
        self.assertEqual(self.view(self.a), self.view(self.b))

    def paper(self):
        make_pdf(self.p("src/paper.pdf"), PAPER)
        self.add(self.src)
        d = self.a.wait(settled)["paper.pdf"]
        return "/api/doc/" + d["id"], d


class Work(Two):
    def test_everything_is_restored(self):
        make_docx(self.p("src/w.docx"), BODY)
        self.write("src/blob.bin", bytes(range(256)) * 50)
        url, d = self.paper()
        c = self.a.api("POST", url + "/clips", {"page": 2, "rect": {"x": 0, "y": 0, "w": .5, "h": .5}})
        ink = [{"color": "#c62828", "width": .01, "points": [[.1, .1], [.2, .2]]}]
        self.a.api("PATCH", "/api/clip/" + c["id"], {"ink": ink, "caption": "from A"})
        self.a.api("POST", url + "/points", {"text": "mine", "note": "note from A"})
        self.a.api("PATCH", url, {"pos": {"x": 40, "y": 60, "w": 500}, "title": "Renamed"})
        data = self.download(self.a)
        with zipfile.ZipFile(io.BytesIO(data)) as z:  # nothing about this machine is inside
            for n in z.namelist():
                if n.endswith(".json"):
                    self.assertNotIn(self.tmp.encode(), z.read(n))
        shutil.rmtree(self.src)  # the other machine has none of the files
        self.assertEqual(self.restore(self.b, data), {"files": 3, "added": 3})
        self.same()
        for path in ("/api/clip/" + c["id"] + "/image", url + "/page/2", url + "/cover"):
            self.assertEqual(self.b.raw("GET", path)[2][:4], b"\x89PNG", path)
        self.assertEqual(self.b.raw("GET", url + "/file")[2][:5], b"%PDF-")
        # the Word file shows the very same pages, so its clips line up
        w = self.a.docs()["w.docx"]["id"]
        pages = [next(pathlib.Path(s.data, "cache", w).rglob("doc.pdf")) for s in (self.a, self.b)]
        self.assertEqual(read(pages[0]), read(pages[1]))
        self.b.stop()
        self.b.start()
        self.b.wait(settled)
        self.same()

    def test_back_and_forth_and_both_edited(self):
        url, d = self.paper()
        p, gone = d["points"][0]["id"], d["points"][1]["id"]
        c = self.a.api("POST", url + "/clips", {"page": 1, "rect": {"x": 0, "y": 0, "w": .5, "h": .5}})["id"]
        self.restore(self.b, self.download(self.a))
        for s, n in ((self.a, "A"), (self.b, "B")):  # both go on working
            s.api("PATCH", "/api/point/" + p, {"note": "written on " + n})
            s.api("POST", url + "/points", {"text": "point " + n})
            s.api("PATCH", "/api/clip/" + c, {"ink": [{"color": "#000", "width": .01, "points": [[.1, .1 if n == "A" else .9]]}]})
        self.a.api("PATCH", url, {"title": "Title A"})
        self.b.api("DELETE", "/api/point/" + gone)
        self.restore(self.a, self.download(self.b))
        self.restore(self.b, self.download(self.a))
        self.same()
        d = self.a.docs()["paper.pdf"]
        note = next(x["note"] for x in d["points"] if x["id"] == p)
        self.assertIn("written on A", note)
        self.assertIn("written on B", note)
        self.assertLessEqual({"point A", "point B"}, {x["text"] for x in d["points"]})
        self.assertNotIn(gone, [x["id"] for x in d["points"]])  # deleted on B stays deleted
        self.assertEqual((len(d["clips"][0]["ink"]), d["title"]), (2, "Title A"))
        before = self.view(self.a)
        self.restore(self.a, self.download(self.b))
        self.assertEqual(self.view(self.a), before)

    def test_an_older_download_brings_back_what_is_gone(self):
        url, d = self.paper()
        mine = self.a.api("POST", url + "/points", {"text": "precious", "note": "text"})["id"]
        backup = self.download(self.a)
        self.a.api("DELETE", "/api/point/" + mine)
        self.a.api("POST", url + "/points", {"text": "newer"})
        self.a.api("DELETE", "/api/sources", {"path": self.src})
        self.assertEqual(self.a.docs(), {})
        self.assertEqual(self.restore(self.a, backup)["added"], 1)
        self.assertLessEqual({"precious", "newer"}, {x["text"] for x in self.a.docs()["paper.pdf"]["points"]})
        self.assertEqual(self.a.raw("GET", url + "/page/3")[0], 200)

    def test_same_file_on_both_machines_is_one_card(self):
        make_pdf(self.p("src/paper.pdf"), PAPER)
        shutil.copytree(self.src, self.p("src-b"))
        self.add(self.src)
        self.b.api("POST", "/api/sources", {"path": self.p("src-b")})
        for s, n in ((self.a, "A"), (self.b, "B")):
            d = s.wait(settled)["paper.pdf"]
            s.api("POST", f"/api/doc/{d['id']}/points", {"text": "point " + n})
        self.restore(self.b, self.download(self.a))
        self.restore(self.a, self.download(self.b))
        self.same()
        self.assertEqual(len(self.b.api("GET", "/api/wall")["docs"]), 1)
        self.assertEqual(sorted(x["text"] for x in self.a.docs()["paper.pdf"]["points"]),
                         sorted(["real quote", "invented quote", "another", "point A", "point B"]))

    def test_new_version_travels_and_originals_stay(self):
        url, d = self.paper()
        self.restore(self.b, self.download(self.a))
        shutil.copytree(self.src, self.p("src-b"))
        self.b.api("POST", "/api/sources", {"path": self.p("src-b")})  # a folder added later does not duplicate
        docs = self.b.api("GET", "/api/wall")["docs"]
        self.assertEqual([x["id"] for x in docs], [d["id"]])
        self.assertTrue(docs[0]["path"].startswith(self.p("src-b")))
        old = read(self.p("src-b/paper.pdf"))
        make_pdf(self.p("src/paper.pdf"), PAPER + ["highlighted"])
        self.a.wait(lambda x: x["paper.pdf"]["pages"] == 8 and settled(x), "new version")
        self.restore(self.b, self.download(self.a))
        self.assertEqual((len(self.b.docs()), self.b.docs()["paper.pdf"]["pages"]), (1, 8))
        self.assertEqual(read(self.p("src-b/paper.pdf")), old)
        self.restore(self.a, self.download(self.b))
        self.assertEqual(self.a.docs()["paper.pdf"]["pages"], 8)  # B's old copy did not win
        make_pdf(self.p("src-b/paper.pdf"), PAPER + ["edited", "on B"])
        self.b.wait(lambda x: x["paper.pdf"]["pages"] == 9 and settled(x), "edited on B")
        self.restore(self.a, self.download(self.b))
        self.assertEqual(self.a.docs()["paper.pdf"]["pages"], 9)
        self.same()


class Trouble(Two):
    def test_bad_files_change_nothing(self):
        url, d = self.paper()
        good = self.download(self.a)
        self.a.api("PATCH", url, {"title": "Now"})
        before = self.view(self.a)

        def altered(change):
            out = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(good)) as z, zipfile.ZipFile(out, "w") as w:
                files = {n: z.read(n) for n in z.namelist()}
                change(files)
                for n, v in files.items():
                    w.writestr(n, v)
            return out.getvalue()
        doc, pdf = f"docs/{d['id']}.json", f"files/{d['id']}.pdf"

        def edit(name, **new):
            return lambda f: f.update({name: json.dumps({**json.loads(f[name]), **new})})
        for data in (b"not a zip", good[:len(good) // 2], altered(lambda f: f.pop("manifest.json")), altered(lambda f: f.pop(pdf)),
                     altered(lambda f: f.update({pdf: b"%PDF-swapped"})), altered(edit(doc, ext="../../evil")),
                     altered(edit(doc, points=[{"id": 1}])), altered(edit("manifest.json", format=2)),
                     altered(edit("manifest.json", id="../../x"))):
            for s in (self.a, self.b):
                self.assertTrue(self.restore(s, data, expect=400)["error"])
        self.assertEqual(self.view(self.a), before)
        self.assertEqual(self.b.docs(), {})
        extra = altered(lambda f: f.update({"../../evil.txt": b"x", "files/evil.sh": b"x"}))  # members nobody named are ignored
        self.restore(self.b, extra)
        self.assertEqual(sorted(os.listdir(self.p("data-b/library"))), [d["id"] + ".pdf"])
        self.assertEqual([n for n in os.listdir(self.p("data-b/transfer"))], [])
        self.restore(self.a, good, expect=403, Origin="http://evil.example")
        self.assertEqual(self.a.raw("POST", "/api/import", {})[0], 415)

    def test_command_line(self):
        self.paper()

        def cli(s, *args):
            return subprocess.run([sys.executable, os.path.join(ROOT, "wall"), *args], env=dict(s.env, PAPER_WALL_NO_OPEN="1"),
                                  capture_output=True, text=True, timeout=60, cwd=self.tmp)
        for s in (self.a, self.b):  # started through the launcher, as people do
            s.stop()
        try:
            r = cli(self.a, "export", "mine.zip")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotEqual(cli(self.a, "export", "mine.zip").returncode, 0)  # never overwrites
            r = cli(self.b, "import", "mine.zip")
            self.assertIn("restored 1 files, 1 new here", r.stdout, r.stderr)
            self.b.wait(settled)
            self.same()
        finally:
            for s in (self.a, self.b):
                cli(s, "stop")


class Merge(unittest.TestCase):
    def test_items(self):
        def one(b, o, x):
            return {**o, "v": workspace.pick(b.get("v"), o["v"], x["v"])}

        def ids(*pairs):
            return [{"id": i, "v": v} for i, v in pairs]
        base = ids(("a", 1), ("b", 1), ("c", 1))
        got = workspace.merge_items(base, ids(("a", 2), ("c", 1)), ids(("a", 1), ("n", 5), ("b", 1), ("c", 3)), one)
        self.assertEqual(got, ids(("a", 2), ("n", 5), ("c", 3)))  # b was deleted here, n added there
        self.assertEqual(workspace.merge_items(base[:1], [], ids(("a", 9)), one), ids(("a", 9)))  # edited beats deleted
        self.assertEqual(workspace.pick_text("", "x", "y"), "x\n\n⇄ y")
        self.assertEqual(workspace.pick_text("x", "x more", "x"), "x more")


del Base  # so its own (empty) case is not collected twice
if __name__ == "__main__":
    unittest.main()
