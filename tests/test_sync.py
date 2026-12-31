"""Two real servers (two machines) that share a workspace through a bare git repository."""
import json
import os
import shutil
import subprocess
import time
import unittest
from unittest import mock

from test_paper_wall import BODY, Base, Server, make_docx, make_pdf, settled

import sync


PAPER = [BODY[i * 90:i * 90 + 90] for i in range(7)]  # enough text for a summary


def read(path):
    with open(path, "rb") as f:
        return f.read()


class Two(Base):
    def setUp(self):
        super().setUp()
        self.repo = self.p("shared.git")
        subprocess.run(["git", "init", "-q", "--bare", self.repo], check=True)
        self.a = self.srv
        self.b = Server(self.p("data-b"), self.p("ask.py"))
        self.b.start()

    def tearDown(self):
        self.b.stop()
        super().tearDown()

    def connect(self, *servers):
        for s in servers or (self.a, self.b):
            s.api("POST", "/api/sync", {"url": self.repo})
            self.done(s)

    def done(self, s, state="ok"):
        for _ in range(400):
            st = s.api("GET", "/api/rev")["sync"]
            if st["state"] != "running":
                self.assertEqual(st["state"], state, st)
                return st
            time.sleep(0.1)
        self.fail("sync never finished")

    def push(self, *servers):
        for s in servers:
            s.wait(settled) if s.docs() else None
            s.api("POST", "/api/sync", {})
            self.done(s)

    def same(self):
        """Both walls show the same work."""
        def view(s):
            return {n: {k: d[k] for k in ("id", "title", "pos", "hidden", "points", "clips", "pages")} | {"tldr": d["summary"]["tldr"]}
                    for n, d in s.docs().items()}
        self.b.wait(settled)
        self.maxDiff = None
        self.assertEqual(view(self.a), view(self.b))

    def start_with_paper(self):
        make_pdf(self.p("src/paper.pdf"), PAPER)
        self.add(self.src)
        d = self.a.wait(settled)["paper.pdf"]
        self.connect()
        self.b.wait(settled)
        return "/api/doc/" + d["id"], d


class Work(Two):
    def test_everything_arrives_and_goes_back(self):
        make_docx(self.p("src/w.docx"), BODY)
        url, d = self.start_with_paper()
        c = self.a.api("POST", url + "/clips", {"page": 2, "rect": {"x": 0, "y": 0, "w": .5, "h": .5}})
        ink = [{"color": "#c62828", "width": .01, "points": [[.1, .1], [.2, .2]]}]
        self.a.api("PATCH", "/api/clip/" + c["id"], {"ink": ink, "caption": "from A"})
        self.a.api("POST", url + "/points", {"text": "mine", "note": "note from A"})
        self.a.api("PATCH", url, {"pos": {"x": 40, "y": 60, "w": 500}, "title": "Renamed"})
        self.push(self.a, self.b)
        self.same()
        b = self.b.docs()["paper.pdf"]
        self.assertEqual((b["title"], b["clips"][0]["ink"], b["pos"]["w"]), ("Renamed", ink, 500))
        for path in ("/api/clip/" + c["id"] + "/image", url + "/page/2", url + "/cover"):
            self.assertEqual(self.b.raw("GET", path)[2][:4], b"\x89PNG", path)
        self.assertEqual(self.b.raw("GET", url + "/file")[2], read(self.p("src/paper.pdf")))
        # the Word file shows the very same pages, so its clips line up
        w = self.a.docs()["w.docx"]["id"]
        pages = [subprocess.run(["find", s.data + "/cache/" + w, "-name", "doc.pdf"], capture_output=True, text=True).stdout.strip()
                 for s in (self.a, self.b)]
        self.assertEqual(read(pages[0]), read(pages[1]))
        # and back, without asking: a change is pushed on its own
        self.b.api("PATCH", "/api/clip/" + c["id"], {"caption": "from B"})
        self.b.api("DELETE", "/api/point/" + b["points"][0]["id"])
        time.sleep(1)
        self.done(self.b)
        self.push(self.a)
        self.same()
        self.assertEqual(self.a.docs()["paper.pdf"]["clips"][0]["caption"], "from B")

    def test_both_edited_nothing_is_lost(self):
        url, d = self.start_with_paper()
        p = d["points"][0]["id"]
        c = self.a.api("POST", url + "/clips", {"page": 1, "rect": {"x": 0, "y": 0, "w": .5, "h": .5}})["id"]
        self.push(self.a, self.b)
        for s in (self.a, self.b):  # both offline, both working
            s.api("POST", "/api/sync", {"url": None})
        for s, n in ((self.a, "A"), (self.b, "B")):
            s.api("PATCH", "/api/point/" + p, {"note": "written on " + n})
            s.api("POST", url + "/points", {"text": "point " + n})
            s.api("PATCH", "/api/clip/" + c, {"ink": [{"color": "#000", "width": .01, "points": [[.1, .1 if n == "A" else .9]]}]})
        self.a.api("PATCH", url, {"title": "Title A"})
        self.b.api("PATCH", url, {"hidden": True})
        self.connect()
        self.push(self.a)
        self.same()
        d = self.a.docs()["paper.pdf"]
        note = next(x["note"] for x in d["points"] if x["id"] == p)
        self.assertIn("written on A", note)
        self.assertIn("written on B", note)
        self.assertLessEqual({"point A", "point B"}, {x["text"] for x in d["points"]})
        self.assertEqual((len(d["clips"][0]["ink"]), d["title"], d["hidden"]), (2, "Title A", True))

    def test_same_file_on_both_machines_is_one_card(self):
        make_pdf(self.p("src/paper.pdf"), PAPER)
        shutil.copytree(self.src, self.p("src-b"))
        self.add(self.src)
        self.b.api("POST", "/api/sources", {"path": self.p("src-b")})
        for s, n in ((self.a, "A"), (self.b, "B")):
            d = s.wait(settled)["paper.pdf"]
            s.api("POST", f"/api/doc/{d['id']}/points", {"text": "point " + n})
        self.connect()
        self.push(self.a)
        self.same()
        points = [x["text"] for x in self.a.docs()["paper.pdf"]["points"]]
        self.assertEqual(sorted(points), sorted(["real quote", "invented quote", "another", "point A", "point B"]))
        self.assertEqual(len(self.b.api("GET", "/api/wall")["docs"]), 1)

    def test_folder_added_later_does_not_duplicate(self):
        url, d = self.start_with_paper()
        shutil.copytree(self.src, self.p("src-b"))
        self.b.api("POST", "/api/sources", {"path": self.p("src-b")})
        docs = self.b.api("GET", "/api/wall")["docs"]
        self.assertEqual([x["id"] for x in docs], [d["id"]])
        self.assertTrue(docs[0]["path"].startswith(self.p("src-b")))
        shutil.rmtree(self.p("src-b"))  # gone again: the synced copy takes over
        self.b.wait(lambda x: "/workspace/" in x["paper.pdf"]["path"] and not x["paper.pdf"]["missing"], "library copy")

    def test_new_version_travels_and_originals_stay(self):
        url, d = self.start_with_paper()
        shutil.copytree(self.src, self.p("src-b"))
        self.b.api("POST", "/api/sources", {"path": self.p("src-b")})
        old = read(self.p("src-b/paper.pdf"))
        make_pdf(self.p("src/paper.pdf"), PAPER + ["highlighted"])
        self.a.wait(lambda x: x["paper.pdf"]["pages"] == 8 and settled(x), "new version")
        self.push(self.a, self.b)
        self.b.wait(lambda x: x["paper.pdf"]["pages"] == 8 and settled(x), "new version on B")
        time.sleep(1)
        self.assertEqual(len(self.b.docs()), 1)
        self.assertEqual(read(self.p("src-b/paper.pdf")), old)
        self.push(self.b, self.a)
        self.assertEqual(self.a.docs()["paper.pdf"]["pages"], 8)  # B's old copy did not win
        make_pdf(self.p("src-b/paper.pdf"), PAPER + ["edited", "on B"])
        self.b.wait(lambda x: x["paper.pdf"]["pages"] == 9 and settled(x), "edited on B")
        self.push(self.b, self.a)
        self.a.wait(lambda x: x["paper.pdf"]["pages"] == 9 and settled(x), "B's edit on A")
        self.same()


class Trouble(Two):
    def test_errors_and_foreign_content(self):
        s = self.a
        self.assertEqual(s.raw("POST", "/api/sync", {})[0], 400)
        for bad in ("--upload-pack=touch x", "ext::sh -c id", "relative", self.p("nowhere.git")):
            self.assertEqual(s.raw("POST", "/api/sync", {"url": bad})[0], 400, bad)
        self.assertEqual(s.raw("POST", "/api/sync", {"url": self.repo}, {"Origin": "http://evil.example"})[0], 403)
        clone = self.p("clone")  # a repository that already has a README keeps it
        subprocess.run(["git", "clone", "-q", self.repo, clone], check=True, stderr=subprocess.DEVNULL)

        def commit(name, text):
            os.makedirs(os.path.dirname(os.path.join(clone, name)) or clone, exist_ok=True)
            with open(os.path.join(clone, name), "w") as f:
                f.write(text)
            git = ["git", "-C", clone, "-c", "user.name=x", "-c", "user.email=x@x"]
            subprocess.run([*git, "add", "-A"], check=True)
            subprocess.run([*git, "commit", "-qm", "x"], check=True)
            subprocess.run([*git, "push", "-q", "origin", "HEAD:main"], check=True)
        commit("README.md", "hello")
        url, d = self.start_with_paper()
        names = subprocess.run(["git", "-C", self.repo, "ls-tree", "-r", "--name-only", "main"], capture_output=True, text=True).stdout
        self.assertIn("README.md", names)
        self.assertIn(f"files/{d['id']}.pdf", names)
        # a damaged document stops the sync and changes nothing
        subprocess.run(["git", "-C", clone, "pull", "-q", "origin", "main"], check=True)
        before = s.docs()
        commit(f"docs/{d['id']}.json", json.dumps({"id": d["id"], "ext": "../../evil"}))
        s.api("POST", "/api/sync", {})
        self.assertIn("not readable", self.done(s, "error")["error"])
        self.assertEqual(s.docs(), before)

    def test_repository_unreachable_then_back(self):
        url, d = self.start_with_paper()
        os.rename(self.repo, self.repo + ".away")
        self.a.api("PATCH", url, {"title": "Offline work"})
        self.a.api("POST", "/api/sync", {})
        self.done(self.a, "error")
        os.rename(self.repo + ".away", self.repo)
        self.push(self.a, self.b)
        self.assertEqual(self.b.docs()["paper.pdf"]["title"], "Offline work")


class Merge(unittest.TestCase):
    def test_public_repository_is_refused(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b'{"private": false}'
        with mock.patch("urllib.request.urlopen", return_value=reply):
            for url in ("https://github.com/a/b.git", "git@github.com:a/b.git", "https://user:tok@github.com/a/b"):
                self.assertTrue(sync.public_on_github(url), url)
        self.assertFalse(sync.public_on_github("/some/where.git"))

    def test_items(self):
        def one(b, o, x):
            return {**o, "v": sync.pick(b.get("v"), o["v"], x["v"])}

        def ids(*pairs):
            return [{"id": i, "v": v} for i, v in pairs]
        base = ids(("a", 1), ("b", 1), ("c", 1))
        got = sync.merge_items(base, ids(("a", 2), ("c", 1)), ids(("a", 1), ("n", 5), ("b", 1), ("c", 3)), one)
        self.assertEqual(got, ids(("a", 2), ("n", 5), ("c", 3)))  # b was deleted here, n added there
        self.assertEqual(sync.merge_items(base[:1], [], ids(("a", 9)), one), ids(("a", 9)))  # edited beats deleted
        self.assertEqual(sync.pick_text("", "x", "y"), "x\n\n⇄ y")
        self.assertEqual(sync.pick_text("x", "x more", "x"), "x more")


del Base  # so its own (empty) case is not collected twice
if __name__ == "__main__":
    unittest.main()
