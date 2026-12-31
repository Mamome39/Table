"""End-to-end tests: a real server on a free port with a temporary data folder and a fake local model."""
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, ROOT)
import server  # noqa: E402

FAKE_ASK = r'''
import json, sys
text = sys.stdin.read()
words = " ".join(text.split("[p1] ", 1)[-1].split()[:10])
print(json.dumps({"tldr": "A fake summary.", "points": [
    {"text": "real quote", "quote": words},
    {"text": "invented quote", "quote": "this sentence is certainly not anywhere in the file at all"},
    {"text": "another", "quote": words}]}))
'''

BODY = ("Alpha navigation policies transfer between robots when the embodiment is encoded explicitly. " * 12)


def make_pdf(path, pages):
    """A tiny valid PDF, one line of text per page."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 8 Tf 20 700 Td ({text}) Tj ET"
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objs)} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(out)


def make_docx(path, text):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                   'wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"'
                   ' Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")


def make_pptx(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ppt/slides/slide1.xml",
                   '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:r><a:t>Zebra slide title</a:t></a:r></a:p></p:sld>')


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, data, ask):
        self.data, self.port = data, free_port()
        self.env = dict(os.environ, PAPER_WALL_DATA=data, PAPER_WALL_PORT=str(self.port),
                        PAPER_WALL_ASK=ask, PAPER_WALL_SCAN="0.3", PAPER_WALL_SYNC_QUIET="0.3",
                        PAPER_WALL_SYNC_EVERY="3600")
        self.proc = None

    def start(self):
        self.proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], env=self.env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                self.api("GET", "/api/rev")
                return
            except OSError:
                time.sleep(0.1)
        raise AssertionError("server did not start")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None

    def raw(self, method, path, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode()
        h = {"Content-Type": "application/json"} if method != "GET" else {}
        h.update(headers or {})
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data, h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def api(self, method, path, body=None, expect=200, **kw):
        status, _, data = self.raw(method, path, body, **kw)
        assert status == expect, (method, path, status, data[:300])
        return json.loads(data)

    def docs(self):
        return {d["filename"]: d for d in self.api("GET", "/api/wall")["docs"]}

    def wait(self, cond, what="condition", secs=120):
        end = time.time() + secs
        while time.time() < end:
            docs = self.docs()
            try:
                if cond(docs):
                    return docs
            except KeyError:
                pass
            time.sleep(0.2)
        raise AssertionError(f"timed out: {what}: "
                             f"{[(n, d['status'], d['error'], d['summary']) for n, d in self.docs().items()]}")


def settled(docs):
    return docs and all(d["status"] != "processing" and d["summary"]["status"] not in ("queued", "running")
                        for d in docs.values())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="pw-test-"))
        self.src = os.path.join(self.tmp, "src")
        os.makedirs(self.src)
        ask = os.path.join(self.tmp, "ask.py")
        with open(ask, "w") as f:
            f.write(FAKE_ASK)
        self.srv = Server(os.path.join(self.tmp, "data"), ask)
        self.srv.start()

    def tearDown(self):
        self.srv.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, rel, content):
        path = self.p(rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(content, bytes) else "w") as f:
            f.write(content)
        return path

    def add(self, path, **kw):
        return self.srv.api("POST", "/api/sources", {"path": path}, **kw)


class Sources(Base):
    def test_symlinks_cycles_broken_and_duplicates(self):
        real = self.write("outside/linked.txt", "linked file " * 5)
        self.write("outside/folder/inner.txt", "inside a linked folder " * 5)
        self.write("src/plain.txt", "plain file " * 5)
        self.write("src/.hidden.txt", "no")
        os.symlink(real, self.p("src/link.txt"))
        os.symlink(real, self.p("src/link-again.txt"))
        os.symlink(self.p("outside/folder"), self.p("src/linkdir"))
        os.symlink(self.src, self.p("src/cycle"))
        os.symlink(self.p("src"), self.p("outside/folder/back"))
        os.symlink(self.p("nowhere"), self.p("src/broken"))
        os.mkfifo(self.p("src/pipe"))
        os.symlink(self.src, self.p("srclink"))
        self.add(self.p("srclink"))  # the source itself is a symlink
        self.add(self.src)
        docs = self.srv.wait(settled, "all settled")
        self.assertEqual(len(docs), 3, list(docs))
        self.assertEqual({d["status"] for d in docs.values()}, {"ready"})
        self.assertIn("inner.txt", docs)
        self.assertIn("plain.txt", docs)
        self.assertEqual(len(self.srv.api("GET", "/api/wall")["sources"]), 2)
        self.add(self.p("src/broken"), expect=400)
        self.add(self.p("missing"), expect=400)
        self.add("relative/path", expect=400)
        self.add("/", expect=400)

    def test_dropped_in_rename_change_missing_and_removal(self):
        self.write("src/a.txt", BODY)
        self.add(self.src)
        doc = self.srv.wait(settled)["a.txt"]
        i = doc["id"]
        self.srv.api("POST", f"/api/doc/{i}/points", {"text": "mine", "note": "keep me"})
        clip = self.srv.api("POST", f"/api/doc/{i}/clips", {"page": 1, "rect": {"x": 0, "y": 0, "w": .5, "h": .2}})
        self.srv.api("PATCH", f"/api/clip/{clip['id']}", {"caption": "cap"})

        def kept(d):
            self.assertEqual(d["id"], i)
            self.assertIn("keep me", [p["note"] for p in d["points"]])
            self.assertEqual(d["clips"][0]["caption"], "cap")

        os.rename(self.p("src/a.txt"), self.p("src/renamed é.txt"))
        d = self.srv.wait(lambda d: not d["renamed é.txt"]["missing"], "rename")
        self.assertEqual(len(d), 1)
        kept(d["renamed é.txt"])

        self.write("src/renamed é.txt", "Completely different content now. " * 2000)
        d = self.srv.wait(lambda d: d["renamed é.txt"]["pages"] > 1 and settled(d), "content change")
        kept(d["renamed é.txt"])
        self.assertEqual(self.srv.raw("GET", f"/api/clip/{clip['id']}/image")[0], 200)
        hits = self.srv.api("GET", "/api/search?q=different%20content")
        self.assertEqual(hits[0]["doc"], i)

        os.rename(self.p("src/renamed é.txt"), self.p("away.txt"))
        d = self.srv.wait(lambda d: d["renamed é.txt"]["missing"], "missing")
        kept(d["renamed é.txt"])
        self.assertEqual(self.srv.raw("GET", f"/api/doc/{i}/cover")[0], 200)
        os.rename(self.p("away.txt"), self.p("src/back.txt"))
        d = self.srv.wait(lambda d: not d["back.txt"]["missing"], "came back")
        kept(d["back.txt"])

        self.write("src/later.txt", "dropped in later " * 3)
        self.srv.wait(lambda d: d["later.txt"]["status"] == "ready", "dropped in")
        self.srv.api("DELETE", "/api/sources", {"path": self.src})
        self.assertEqual(self.srv.docs(), {})
        self.add(self.src)
        kept(self.srv.docs()["back.txt"])


class Formats(Base):
    def test_every_kind(self):
        self.write("src/note.txt", BODY)
        self.write("src/README", "a text file without an extension")
        self.write("src/page.html", "<html><body><h1>Visible heading</h1><script>document.write('RAN')</script>"
                                    "<img src='http://127.0.0.1:1/x.png'></body></html>")
        make_docx(self.p("src/w.docx"), BODY)
        make_pptx(self.p("src/deck.pptx"))
        make_pdf(self.p("src/paper.pdf"), ["First page about walls.", "Second page about quokkas."])
        subprocess.run([server.tool("pdftoppm"), "-png", "-r", "20", "-singlefile", self.p("src/paper.pdf"),
                        self.p("src/pic")], check=True)
        self.write("src/blob.bin", bytes(range(256)) * 50)
        self.write("src/corrupt.pdf", b"%PDF-1.7\nnot really a pdf" + bytes(range(256)))
        self.write("src/-dash file 論文.txt", "odd name " * 9)
        self.write("src/sp ace & 'quote'.pdf", pathlib.Path(self.p("src/paper.pdf")).read_bytes() + b"\n% other\n")
        self.add(self.src)
        docs = self.srv.wait(settled, "all settled")
        self.assertEqual(len(docs), 11, list(docs))
        for name, d in docs.items():
            with self.subTest(name):
                if name == "corrupt.pdf":
                    self.assertEqual(d["status"], "error")
                    self.assertTrue(d["error"])
                    self.assertEqual(self.srv.raw("GET", f"/api/doc/{d['id']}/cover")[0], 404)
                    continue
                self.assertEqual(d["status"], "ready", d["error"])
                if name == "blob.bin":
                    self.assertEqual(d["pages"], 0)
                    self.srv.api("POST", f"/api/doc/{d['id']}/points", {"text": "notes still work"})
                    continue
                self.assertGreaterEqual(d["pages"], 1)
                for url in ("cover", "page/1", "page/1/thumb"):
                    status, _, data = self.srv.raw("GET", f"/api/doc/{d['id']}/{url}")
                    self.assertEqual((status, data[:4]), (200, b"\x89PNG"), url)
                c = self.srv.api("POST", f"/api/doc/{d['id']}/clips",
                                 {"page": 1, "rect": {"x": .1, "y": .1, "w": .4, "h": .3}})
                status, headers, data = self.srv.raw("GET", f"/api/clip/{c['id']}/image")
                self.assertEqual((status, data[:4]), (200, b"\x89PNG"))
                self.assertEqual(int.from_bytes(data[16:20], "big"), c["w_px"])
                self.assertEqual(self.srv.raw("GET", f"/api/clip/{c['id']}/image",
                                              headers={"If-None-Match": headers["ETag"]})[0], 304)

        def found(q):
            return {h["doc"] for h in self.srv.api("GET", "/api/search?q=" + q)}

        self.assertIn(docs["paper.pdf"]["id"], found("quokkas"))
        self.assertIn(docs["deck.pptx"]["id"], found("zebra"))
        self.assertIn(docs["w.docx"]["id"], found("embodiment"))
        self.assertIn(docs["page.html"]["id"], found("visible%20heading"))
        self.assertNotIn(docs["page.html"]["id"], found("RAN"))
        self.assertNotIn(docs["page.html"]["id"], found("document.write"))
        _, h, _ = self.srv.raw("GET", f"/api/doc/{docs['paper.pdf']['id']}/file")
        self.assertTrue(h["Content-Disposition"].startswith("inline"))
        _, h, _ = self.srv.raw("GET", f"/api/doc/{docs['page.html']['id']}/file")
        self.assertTrue(h["Content-Disposition"].startswith("attachment"))
        self.assertEqual(h["Content-Type"], "application/octet-stream")


class Security(Base):
    def test_host_origin_type_size(self):
        s = self.srv
        for host in ("evil.example", "evil.example:%d" % s.port, "127.0.0.1:8770"):
            self.assertEqual(s.raw("GET", "/api/wall", headers={"Host": host})[0], 403, host)
        self.assertEqual(s.raw("GET", "/api/wall", headers={"Host": f"localhost:{s.port}"})[0], 200)
        body = {"path": self.src}
        for origin in ("http://evil.example", "null", "http://127.0.0.1:8770", f"https://127.0.0.1:{s.port}"):
            self.assertEqual(s.raw("POST", "/api/sources", body, {"Origin": origin})[0], 403, origin)
        self.assertEqual(s.raw("POST", "/api/sources", body, {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(s.raw("DELETE", "/api/sources", body, {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(s.api("GET", "/api/wall")["sources"], [])
        self.assertEqual(s.raw("POST", "/api/sources", body, {"Origin": f"http://localhost:{s.port}"})[0], 200)
        status, headers, _ = s.raw("OPTIONS", "/api/wall")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        with socket.create_connection(("127.0.0.1", s.port)) as c:
            c.sendall(f"POST /api/order HTTP/1.1\r\nHost: 127.0.0.1:{s.port}\r\nContent-Type: application/json\r\n"
                      f"Content-Length: {21 * 1024 * 1024}\r\n\r\n".encode())
            self.assertIn(b"413", c.recv(100))

    def test_traversal_and_bad_input(self):
        s = self.srv
        for path in ("/../server.py", "/%2e%2e/server.py", "/..%2fserver.py", "//etc/passwd", "/%2fetc%2fpasswd",
                     "/a/../../server.py", "/.hidden", "/%00", "/api/doc/../cover",
                     "/api/doc/%2e%2e%2f%2e%2e/cover", "/api/clip/..%2f..%2fstate/image"):
            self.assertEqual(s.raw("GET", path)[0], 404, path)
        make_pdf(self.p("src/p.pdf"), ["one"])
        self.add(self.src)
        i = s.wait(settled)["p.pdf"]["id"]
        rect = {"x": 0, "y": 0, "w": 1, "h": 1}
        for body in ({"page": 2, "rect": rect}, {"page": "1", "rect": rect}, {"page": 1, "rect": {"x": 0}},
                     {"page": 1, "rect": {**rect, "w": 0}}, {"page": 1, "rect": {**rect, "x": float("nan")}}):
            s.api("POST", f"/api/doc/{i}/clips", body, expect=400)
        s.api("POST", "/api/doc/0000000000000000/points", {"text": "x"}, expect=404)
        s.api("PATCH", f"/api/doc/{i}", {"title": "New", "hidden": True})
        d = s.docs()["p.pdf"]
        self.assertEqual((d["title"], d["hidden"]), ("New", True))


class Points(Base):
    def test_summary_verification_regenerate_and_editing(self):
        make_pdf(self.p("src/a.pdf"), ["Intro page. " + "filler words here " * 5,
                                       "Second page text " * 8] + [BODY[:95]] * 4)
        self.add(self.src)
        s = self.srv
        d = s.wait(lambda d: d["a.pdf"]["summary"]["status"] == "ready", "summary")["a.pdf"]
        i = d["id"]
        self.assertEqual([p["verified"] for p in d["points"]], [True, False, True])
        self.assertEqual([p["page"] for p in d["points"]], [1, None, 1])
        edited, noted, plain = d["points"]
        s.api("PATCH", f"/api/point/{edited['id']}", {"text": "my words"})
        s.api("PATCH", f"/api/point/{noted['id']}", {"note": "my note"})
        mine = s.api("POST", f"/api/doc/{i}/points", {"text": "own point", "page": 2})
        s.api("POST", f"/api/doc/{i}/summarize", {})
        d = s.wait(lambda d: d["a.pdf"]["summary"]["status"] == "ready", "regenerate")["a.pdf"]
        by_id = {p["id"]: p for p in d["points"]}
        self.assertEqual(by_id[edited["id"]]["text"], "my words")
        self.assertEqual(by_id[noted["id"]]["note"], "my note")
        self.assertIn(mine["id"], by_id)
        self.assertNotIn(plain["id"], by_id)
        self.assertEqual(len(d["points"]), 6)
        ids = [p["id"] for p in d["points"]][::-1]
        s.api("POST", f"/api/doc/{i}/points/order", {"ids": ids})
        self.assertEqual([p["id"] for p in s.docs()["a.pdf"]["points"]], ids)
        s.api("DELETE", f"/api/point/{mine['id']}", {})
        self.assertEqual(len(s.docs()["a.pdf"]["points"]), 5)

    def test_typing_that_lands_after_regenerate_is_kept(self):
        self.write("src/a.txt", BODY)
        self.add(self.src)
        s = self.srv
        d = s.wait(lambda d: d["a.txt"]["summary"]["status"] == "ready", "summary")["a.txt"]
        i, (first, second, third) = d["id"], d["points"]
        s.api("POST", f"/api/doc/{i}/summarize", {})
        d = s.wait(lambda d: d["a.txt"]["summary"]["status"] == "ready"
                   and first["id"] not in [p["id"] for p in d["a.txt"]["points"]], "regenerate")["a.txt"]
        self.assertEqual(len(d["points"]), 3)
        # an empty change brings nothing back; real text revives the point where it was
        s.api("PATCH", f"/api/point/{first['id']}", {"note": ""})
        self.assertEqual(len(s.docs()["a.txt"]["points"]), 3)
        s.api("PATCH", f"/api/point/{second['id']}", {"note": "late note"})
        s.api("PATCH", f"/api/point/{first['id']}", {"text": "late words"})
        points = s.docs()["a.txt"]["points"]
        by_id = {p["id"]: p for p in points}
        self.assertEqual(by_id[second["id"]]["note"], "late note")
        self.assertEqual((by_id[first["id"]]["text"], by_id[first["id"]]["edited"]), ("late words", True))
        self.assertEqual(points[0]["id"], first["id"])
        self.assertEqual(len(points), 5)
        # a point deleted on purpose stays deleted
        s.api("DELETE", f"/api/point/{third['id']}", {})
        s.api("PATCH", f"/api/point/{third['id']}", {"note": "x"}, expect=404)
        self.assertNotIn("retired", s.docs()["a.txt"])

    def test_cover_flag(self):
        self.write("src/a.txt", BODY)
        self.write("src/b.bin", b"\x00\x01\x02" * 50)
        self.add(self.src)
        for d in self.srv.wait(settled, "converted").values():
            self.assertEqual(d["cover"], self.srv.raw("GET", f"/api/doc/{d['id']}/cover")[0] == 200)

    def test_card_position(self):
        shutil.copy(__file__, os.path.join(self.src, "a.txt"))
        self.srv.api("POST", "/api/sources", {"path": self.src})
        d = self.srv.wait(settled)["a.txt"]
        url = "/api/doc/" + d["id"]
        self.assertIsNone(d["pos"])
        self.srv.api("PATCH", url, {"pos": {"x": -40.4, "y": 12, "w": 400}})
        for bad in ({"x": 1, "y": 2}, {"x": float("nan"), "y": 0, "w": 300}, {"x": True, "y": 0, "w": 300},
                    {"x": 10 ** 400, "y": 0, "w": 300}, [1, 2, 3], "left"):
            self.assertEqual(self.srv.raw("PATCH", url, {"pos": bad})[0], 400, bad)
        os.rename(os.path.join(self.src, "a.txt"), os.path.join(self.src, "b.txt"))
        d = self.srv.wait(lambda ds: "b.txt" in ds and settled(ds))["b.txt"]
        self.assertEqual(d["pos"], {"x": -40, "y": 12, "w": 400})
        self.srv.stop()
        self.srv.start()
        self.assertEqual(self.srv.docs()["b.txt"]["pos"], {"x": -40, "y": 12, "w": 400})
        self.srv.api("PATCH", url, {"pos": None})
        self.assertIsNone(self.srv.docs()["b.txt"]["pos"])

    def test_model_down_then_retry(self):
        ask = self.p("ask.py")
        self.write("ask.py", "import sys\nsys.exit('ask: Ollama not reachable at x')\n")
        self.write("src/a.txt", BODY)
        self.add(self.src)
        d = self.srv.wait(lambda d: d["a.txt"]["summary"]["status"] == "error", "error")["a.txt"]
        self.assertIn("Ollama", d["summary"]["error"])
        with open(ask, "w") as f:
            f.write(FAKE_ASK)
        self.srv.api("POST", f"/api/doc/{d['id']}/summarize", {})
        self.srv.wait(lambda d: d["a.txt"]["summary"]["status"] == "ready", "retry")


class State(Base):
    def test_corrupt_state_uses_backup_and_never_starts_empty(self):
        s = self.srv
        self.write("src/a.txt", "short text")
        self.add(self.src)
        i = s.wait(settled)["a.txt"]["id"]
        s.api("POST", f"/api/doc/{i}/points", {"text": "one"})
        s.api("POST", f"/api/doc/{i}/points", {"text": "two"})
        s.stop()
        state = self.p("data", "state.json")
        self.write("data/state.json", "{ truncated")
        s.start()
        self.assertEqual(s.docs()["a.txt"]["id"], i)
        self.assertIn("one", [p["text"] for p in s.docs()["a.txt"]["points"]])
        s.stop()
        self.write("data/state.json", "garbage")
        self.write("data/state.json.bak", "garbage")
        p = subprocess.run([sys.executable, os.path.join(ROOT, "server.py")], env=s.env,
                           capture_output=True, timeout=30)
        self.assertNotEqual(p.returncode, 0)
        with open(state) as f:
            self.assertEqual(f.read(), "garbage")


class Launcher(Base):
    def test_add_and_stop(self):
        self.srv.stop()
        wall = os.path.join(ROOT, "wall")
        env = dict(self.srv.env, PAPER_WALL_NO_OPEN="1")
        self.write("src/-x.txt", "hello there")

        def cli(*args):
            return subprocess.run([sys.executable, wall, *args], env=env, capture_output=True, text=True,
                                  timeout=60, cwd=self.src)
        try:
            r = cli("add", "-x.txt")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("-x.txt", self.srv.docs())
            self.assertEqual(cli().returncode, 0)
        finally:
            r = cli("stop")
        self.assertIn("stopped", r.stdout)
        self.assertIn("not running", cli("stop").stdout)


class Regressions(Base):
    def test_renamed_pdf_still_renders_and_clips(self):
        make_pdf(self.p("src/a.pdf"), ["page one", "page two"])
        self.add(self.src)
        i = self.srv.wait(settled)["a.pdf"]["id"]
        os.rename(self.p("src/a.pdf"), self.p("src/b.pdf"))
        self.srv.wait(lambda d: not d["b.pdf"]["missing"] and settled(d), "rename")
        status, _, data = self.srv.raw("GET", f"/api/doc/{i}/page/2")  # never rendered before the rename
        self.assertEqual((status, data[:4]), (200, b"\x89PNG"))
        self.srv.api("POST", f"/api/doc/{i}/clips", {"page": 2, "rect": {"x": 0, "y": 0, "w": .5, "h": .5}})

    def test_new_extension_rebuilds_the_preview(self):
        self.write("src/a.bin", bytes(range(256)) * 4)
        self.add(self.src)
        self.assertEqual(self.srv.wait(settled)["a.bin"]["pages"], 0)
        os.rename(self.p("src/a.bin"), self.p("src/a.txt"))  # same bytes, now decoded as text
        self.srv.wait(lambda d: d["a.txt"]["pages"] >= 1 and settled(d), "re-read as text")

    def test_odd_stroke_input_cannot_break_saving(self):
        make_pdf(self.p("src/a.pdf"), ["one"])
        self.add(self.src)
        i = self.srv.wait(settled)["a.pdf"]["id"]
        c = self.srv.api("POST", f"/api/doc/{i}/clips", {"page": 1, "rect": {"x": 0, "y": 0, "w": 1, "h": 1}})
        stroke = {"color": "#000", "width": .01, "points": [[0, 0]], "tool": "\ud800", "opacity": float("nan")}
        self.srv.api("PATCH", f"/api/clip/{c['id']}", {"ink": [stroke]})
        self.assertNotIn(b"NaN", self.srv.raw("GET", "/api/wall")[2])
        self.srv.api("PATCH", f"/api/doc/{i}", {"title": "still saves"})


class Units(unittest.TestCase):
    def test_model_surrogates_are_cleaned(self):
        tldr, pts = server.parse_summary(json.dumps(
            {"tldr": "bad \ud800", "points": [{"text": "t \udfff", "quote": "q"}] * 3}))
        (tldr + pts[0]["text"]).encode("utf-8")

    def test_chrome_is_retried_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake, out = os.path.join(tmp, "chrome"), os.path.join(tmp, "o.pdf")
            with open(fake, "w") as f:  # prints nothing the first time
                f.write('#!/bin/sh\n[ -e "$0.ran" ] || { touch "$0.ran"; echo boom >&2; exit 1; }\n'
                        'for a; do case "$a" in --print-to-pdf=*) echo pdf > "${a#*=}";; esac; done\n')
            os.chmod(fake, 0o755)
            real, server.CHROME, server.TMP = (server.CHROME, server.TMP), fake, tmp
            try:
                server.chrome_pdf("x", out, tmp)
            finally:
                server.CHROME, server.TMP = real
            self.assertTrue(os.path.getsize(out))


class Quotes(unittest.TestCase):
    def test_locate(self):
        pages = ["nothing here", "We propose an efﬁcient naviga-\ntion   policy, that “generalizes” well."]
        self.assertEqual(server.locate('an efficient navigation policy that "generalizes"', pages), 2)
        self.assertEqual(server.locate("We propose an efficient ... policy that generalizes well", pages), 2)
        self.assertIsNone(server.locate("an entirely invented sentence about robots", pages))
        self.assertIsNone(server.locate("policy", pages))


if __name__ == "__main__":
    unittest.main()
