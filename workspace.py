"""The whole workspace as one file: download it here, open it on another machine.

The zip holds
    manifest.json        which download this is, and which earlier ones its work builds on
    docs/<id>.json       title, place, points, notes, clips, ink and summary of one document
    files/<id>.<ext>     the document itself
    previews/<id>.pdf    the pages made from a non-PDF, so clips line up on every machine
No paths, folder names or settings of the machine are in it.

Opening one never throws work away. It is merged item by item against the last download both sides know, so work can go
back and forth between machines. Files that come in are kept in data/library; local originals are never written.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from zlib import error as zlib_error

LIB = "library"  # the "source" of a document that came in with a workspace, not from a folder of this machine
MAX_UPLOAD = 16 * 1024 ** 3
MAX_JSON = 50 * 1024 * 1024
KEEP = 30  # downloads remembered as common ground for later merges


class WorkspaceError(Exception):
    pass


class Busy(Exception):
    """Something is still being prepared; try again shortly."""


# ---------------------------------------------------------------- merging (pure functions)

def pick(b, o, t):
    """Three-way choice: whoever changed it; ours when both did."""
    return t if o == b else o


def pick_text(b, o, t):
    """Like pick, but two different edits are both kept."""
    if o == t or t == b:
        return o
    if o == b or (o or "") in (t or ""):
        return t
    return o if (t or "") in o else f"{o}\n\n⇄ {t}"


def merge_items(b, o, t, one):
    B, O, T = ({x["id"]: x for x in side or []} for side in (b, o, t))
    keep = {}
    for i in {**O, **T}:
        if i in O and i in T:
            keep[i] = one(B.get(i, {}), O[i], T[i])
        else:
            x = O.get(i) or T.get(i)
            if i not in B or x != B[i]:  # new, or deleted there but edited here: keep it
                keep[i] = x
    # an order nobody touched here follows the other side, so that both machines end up with the same one
    first, second = (T, O) if list(O) == list(B) else (O, T)
    out, before = [i for i in first if i in keep], None
    for i in second:
        if i in keep and i not in first:
            out.insert(out.index(before) + 1 if before in out else len(out), i)
        before = i
    return [keep[i] for i in out]


def merge_point(b, o, t):
    text = pick(b.get("text"), o["text"], t["text"])
    note = pick_text(b.get("note", ""), o["note"], t["note"])
    if o["text"] != t["text"] and b.get("text") not in (o["text"], t["text"]):
        note = (note + "\n\n" if note else "") + "⇄ " + t["text"]  # both rewrote the point: keep the other wording
    return {**o, "text": text, "note": note, "edited": o["edited"] or t["edited"]}


def merge_ink(b, o, t):
    if o == b:
        return t  # as is, so that the stacking order ends up the same everywhere
    return [s for s in o if s in t or s not in b] + [s for s in t if s not in o and s not in b]


def merge_box(b, o, t):
    return {k: (pick_text if k == "text" else pick)(b.get(k), o[k], t[k]) for k in o}


def merge_clip(b, o, t):
    return {**o, "caption": pick_text(b.get("caption", ""), o["caption"], t["caption"]),
            "ink": merge_ink(b.get("ink", []), o["ink"], t["ink"]),
            "texts": merge_items(b.get("texts"), o["texts"], t["texts"], merge_box)}


def takes_theirs(b, o, t):
    """Does the file itself (and its preview) come from the other side?"""
    if o["hash"] == t["hash"]:
        return o["preview"] != t["preview"] and t["preview"] is not None and t["preview"] != b.get("preview")
    return o["hash"] == b.get("hash")


def merge_doc(b, o, t):
    b = b or {}
    known = {p["id"] for p in b.get("points", [])}

    def fresh(p):
        return p["origin"] == "ai" and not p["edited"] and not p["note"] and p["id"] not in known
    mine = o["points"]
    if any(map(fresh, mine)) and any(map(fresh, t["points"])):
        mine = [p for p in mine if not fresh(p)]  # both sides summarised it: one summary is enough
    content = t if takes_theirs(b, o, t) else o
    out = {**o, **{k: content[k] for k in ("hash", "preview", "file")}}
    same = o["hash"] == t["hash"]
    for k in ("filename", "ext"):
        out[k] = pick(b.get(k), o[k], t[k]) if same else content[k]
    for k in ("title", "hidden", "pos", "tldr"):
        out[k] = pick(b.get(k), o[k], t[k])
    out["points"] = merge_items(b.get("points"), mine, t["points"], merge_point)
    out["clips"] = merge_items(b.get("clips"), o["clips"], t["clips"], merge_clip)
    return out


def sha_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Workspace:
    def __init__(self, wall, srv):
        self.wall, self.srv = wall, srv
        self.dir = os.path.join(wall.data, "library")
        self.known = os.path.join(wall.data, "exchanges")
        self.tmp = os.path.join(wall.data, "transfer")
        self.lock = threading.Lock()
        shutil.rmtree(self.tmp, ignore_errors=True)
        for d in (self.dir, self.known, self.tmp):
            os.makedirs(d, exist_ok=True)

    @staticmethod
    def name(d):
        ext = d["ext"] if re.fullmatch(r"[\w~+-]{1,16}", d["ext"]) else ""
        return d["id"] + ("." + ext if ext else "")

    def file(self, d):
        return os.path.join(self.dir, self.name(d))

    def preview_path(self, i):
        return os.path.join(self.dir, i + ".preview.pdf")

    def preview(self, d):
        """(pdf, pixel width) that came in for exactly this version of a document, or None."""
        p = d.get("lib_preview")
        if p and p["of"] == d["hash"] and os.path.exists(self.preview_path(d["id"])):
            return self.preview_path(d["id"]), p["px"]
        return None

    def when_idle(self, work):
        """Run work() while nothing changes; wait for files that are still being prepared."""
        wall, end = self.wall, time.time() + 90
        while True:
            try:
                with wall.scan_lock, wall.lock:
                    if wall.converting or any(d["status"] == "processing" and not d["missing"] and not d["removed"]
                                              for d in wall.s["docs"].values()):
                        raise Busy
                    return work()
            except Busy:
                if time.time() > end:
                    raise WorkspaceError("Files are still being prepared. Try again in a moment.")
                time.sleep(0.3)

    def valid(self, i, d):
        s = self.srv

        def ident(v):
            if not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{16}", v):
                raise ValueError("bad id")
            return v

        def flag(v):
            if not isinstance(v, bool):
                raise ValueError("bad flag")
            return v

        def sha(v):
            if not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v):
                raise ValueError("bad hash")
            return v
        if not re.fullmatch(r"[\w~+-]{0,16}", d["ext"]):
            raise ValueError("bad extension")
        return {
            "id": ident(i), "filename": s.text_field(d["filename"], "name", 1000), "ext": d["ext"], "hash": sha(d["hash"]),
            "file": flag(d["file"]),
            "preview": d["preview"] and {"sha": sha(d["preview"]["sha"]), "px": int(s.number(d["preview"]["px"], 0, 1e6))},
            "title": None if d["title"] is None else s.text_field(d["title"], "title", 500), "hidden": flag(d["hidden"]),
            "pos": s.card_pos(d["pos"]), "tldr": None if d["tldr"] is None else s.text_field(d["tldr"], "summary"),
            "points": [{"id": ident(p["id"]), "text": s.text_field(p["text"], "text"), "note": s.text_field(p["note"], "note", 10 ** 6),
                        "page": None if p["page"] is None else int(s.number(p["page"], 1, 1e6)), "verified": flag(p["verified"]),
                        "origin": "ai" if p["origin"] == "ai" else "me", "edited": flag(p["edited"])} for p in d["points"]],
            "clips": [{"id": ident(c["id"]), "page": int(s.number(c["page"], 1, 1e6)), "rect": s.valid_rect(c["rect"]),
                       "caption": s.text_field(c["caption"], "caption", 10 ** 6), "ink": s.valid_ink(c["ink"]),
                       "texts": s.valid_texts(c["texts"]), "w_px": int(s.number(c["w_px"], 1, 1e5)),
                       "h_px": int(s.number(c["h_px"], 1, 1e5))} for c in d["clips"]]}

    def shared(self, d):
        """What goes out about a document, and the preview file that belongs to it."""
        meta = self.wall.meta(d) if d["hash"] else None
        pdf = meta["pdf"] if meta and meta["pdf"] and d["ext"] != "pdf" and os.path.exists(meta["pdf"]) else None
        out = json.loads(json.dumps({
            "id": d["id"], "filename": self.srv.clean(d["filename"]), "ext": self.name(d)[17:], "hash": d["hash"],
            "file": not d["missing"] and os.path.exists(d["path"]),
            "preview": {"sha": sha_of(pdf), "px": meta.get("px_width") or 0} if pdf else None,
            "title": d["title"], "hidden": d["hidden"], "pos": d.get("pos"), "tldr": d["summary"]["tldr"] or None,
            "points": d["points"], "clips": d["clips"]}))
        return out, pdf

    def remember(self, ident, docs):
        self.srv.write_json(os.path.join(self.known, ident + ".json"), docs)
        for old in self.lineage()[:-KEEP]:
            os.unlink(os.path.join(self.known, old + ".json"))

    def lineage(self):
        """Downloads made or opened here, oldest first."""
        names = [n for n in os.listdir(self.known) if re.fullmatch(r"[0-9a-f]{16}\.json", n)]
        return [n[:16] for n in sorted(names, key=lambda n: os.stat(os.path.join(self.known, n)).st_mtime_ns)]

    # -- download

    def pack(self):
        """Write the zip; returns its name in self.tmp."""
        with self.lock:
            for n in os.listdir(self.tmp):
                if n.endswith(".zip") and time.time() - os.stat(os.path.join(self.tmp, n)).st_mtime > 600:
                    os.unlink(os.path.join(self.tmp, n))  # never fetched
            todo = self.when_idle(lambda: [(*self.shared(d), d["path"]) for d in self.wall.s["docs"].values() if not d["removed"]])
            need = sum(os.path.getsize(p) for t, _, p in todo if t["file"]) * 1.1 + 100 * 1024 * 1024
            if shutil.disk_usage(self.tmp).free < need:
                raise WorkspaceError("There is not enough free disk space to build the download.")
            ident = secrets.token_hex(8)
            part = os.path.join(self.tmp, ident + ".part")
            try:
                with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
                    for t, pdf, path in todo:
                        try:
                            if t["file"] and not self.put(z, "files/" + self.name(t), path, t["hash"]):
                                raise WorkspaceError(f"{t['filename']} changed while it was being packed. Try again.")
                            if pdf and not self.put(z, f"previews/{t['id']}.pdf", pdf, t["preview"]["sha"]):
                                raise WorkspaceError(f"{t['filename']} changed while it was being packed. Try again.")
                        except OSError:
                            raise WorkspaceError(f"{t['filename']} could not be read.")
                        z.writestr(f"docs/{t['id']}.json", json.dumps(t, indent=1, ensure_ascii=False))
                    z.writestr("manifest.json", json.dumps({"app": "paper-wall", "format": 1, "id": ident,
                                                            "seen": self.lineage(), "made": int(time.time())}))
                os.replace(part, os.path.join(self.tmp, ident + ".zip"))
            finally:
                if os.path.exists(part):
                    os.unlink(part)
            self.remember(ident, {t["id"]: t for t, _, _ in todo})
            return ident

    @staticmethod
    def put(z, name, path, sha):
        h = hashlib.sha256()
        info = zipfile.ZipInfo(name, time.localtime()[:6])
        info.external_attr = 0o644 << 16
        with open(path, "rb") as f, z.open(info, "w", force_zip64=True) as out:  # stored: documents hardly shrink
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
                out.write(block)
        return h.hexdigest() == sha

    # -- restore

    def open(self, path):
        """Merge a downloaded workspace into the wall. Returns {files, added}."""
        with self.lock:
            work = os.path.join(self.tmp, "in-" + secrets.token_hex(4))
            os.makedirs(work)
            try:
                try:
                    with zipfile.ZipFile(path) as z:
                        manifest, theirs = self.read(z)
                        staged = self.unpack(z, theirs, work)
                except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, zlib_error):
                    raise WorkspaceError("This file is damaged or is not a Paper Wall workspace.")
                return self.when_idle(lambda: self.apply(manifest, theirs, staged))
            finally:
                shutil.rmtree(work, ignore_errors=True)

    def read(self, z):
        def load(name):
            if z.getinfo(name).file_size > MAX_JSON:
                raise ValueError("too large")
            return json.loads(z.read(name))
        try:
            m = load("manifest.json")
            if m["app"] != "paper-wall" or not re.fullmatch(r"[0-9a-f]{16}", m["id"]) or not isinstance(m["seen"], list):
                raise ValueError("not ours")
        except (KeyError, ValueError, TypeError):
            raise WorkspaceError("This is not a Paper Wall workspace.")
        if m["format"] != 1:
            raise WorkspaceError("This workspace comes from a newer Paper Wall. Update the app here first.")
        docs = {}
        for n in z.namelist():
            if re.fullmatch(r"docs/[0-9a-f]{16}\.json", n):
                try:
                    docs[n[5:21]] = self.valid(n[5:21], load(n))
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError, self.srv.ApiError):
                    raise WorkspaceError("This workspace is damaged. Nothing was changed.")
        if len(docs) > self.srv.MAX_FILES:
            raise WorkspaceError("This workspace holds too many files.")
        return m, docs

    def unpack(self, z, theirs, work):
        """Only the members the documents name, each checked against its hash."""
        names = set(z.namelist())
        want = [("files/" + self.name(t), t["hash"], i) for i, t in theirs.items() if t["file"]]
        want += [(f"previews/{i}.pdf", t["preview"]["sha"], i + ".preview") for i, t in theirs.items() if t["preview"]]
        if any(n not in names for n, _, _ in want):
            raise WorkspaceError("This workspace is incomplete. Nothing was changed.")
        if sum(z.getinfo(n).file_size for n, _, _ in want) + 200 * 1024 * 1024 > shutil.disk_usage(work).free:
            raise WorkspaceError("There is not enough free disk space for this workspace.")
        out = {}
        for n, sha, key in want:
            out[key] = os.path.join(work, key)
            h, left = hashlib.sha256(), z.getinfo(n).file_size
            with z.open(n) as f, open(out[key], "wb") as g:
                for block in iter(lambda: f.read(1 << 20), b""):
                    left -= len(block)
                    if left < 0:
                        raise WorkspaceError("This workspace is damaged. Nothing was changed.")
                    h.update(block)
                    g.write(block)
            if h.hexdigest() != sha:
                raise WorkspaceError("This workspace is damaged. Nothing was changed.")
        return out

    def adopt_ids(self, theirs):
        """The same file, added on two machines separately, becomes one document."""
        wall, docs = self.wall, self.wall.s["docs"]
        for i, d in list(docs.items()):
            if i in theirs or d["removed"]:
                continue
            j = next((j for j, t in theirs.items() if t["hash"] == d["hash"] and j not in docs), None)
            if not j:
                continue
            if i in wall.summarizing:
                raise WorkspaceError("A summary is being written. Try again when it is done.")
            docs[j] = docs.pop(i)
            d["id"] = j
            wall.s["order"] = [j if x == i else x for x in wall.s["order"]]
            for a, b in ((wall.data + "/cache/" + i, wall.data + "/cache/" + j), (self.preview_path(i), self.preview_path(j)),
                         (self.file({**d, "id": i}), self.file(d))):
                if os.path.exists(a):
                    os.rename(a, b)
            if d["source"] == LIB:
                d.update(path=self.file(d), realpath=os.path.realpath(self.file(d)))

    def apply(self, manifest, theirs, staged):
        """Wall and scanner are locked, and everything that comes in has been checked."""
        wall = self.wall
        shutil.copyfile(wall.store.path, os.path.join(wall.data, "state-before-restore.json"))
        self.adopt_ids(theirs)
        here = self.lineage()
        older = manifest["id"] in here  # made from, or already merged into, what is on this wall
        common = {}
        if not older:
            both = [i for i in reversed(manifest["seen"]) if i in here]
            if both:
                with open(os.path.join(self.known, both[0] + ".json"), encoding="utf-8") as f:
                    common = json.load(f)
        docs, redo, added = wall.s["docs"], [], 0
        for i in sorted(theirs, key=lambda k: theirs[k]["filename"].casefold()):
            d, t = docs.get(i), theirs[i]
            if d and d["removed"]:
                d.update(removed=False, missing=True, source=LIB)  # taken off this wall: restoring brings it back
                added += 1
            if d:
                ours, _ = self.shared(d)
                base = common.get(i)
                theirs_file = t["file"] and (not ours["file"] or takes_theirs(base or {}, ours, t))
                if older:  # an earlier download: bring back what is gone since, keep what is newer
                    merged = merge_doc({}, t, ours)
                else:
                    merged = merge_doc(base, ours, t)
                side = t if theirs_file else ours
                merged.update({k: side[k] for k in ("hash", "preview")})
                if ours["hash"] != t["hash"] or older:
                    merged.update({k: side[k] for k in ("filename", "ext")})
            else:
                merged, theirs_file, ours = t, t["file"], None
                added += 1
                d = docs[i] = {"id": i, "path": "", "realpath": "", "source": LIB, "hash": t["hash"], "size": -1, "mtime_ns": -1,
                               "auto_title": "", "pages": 0, "status": "error", "error": "This file was not in the workspace.",
                               "missing": True, "removed": False, "rebuilt": False, "filename": t["filename"], "ext": t["ext"],
                               "summary": {"status": "none", "tldr": "", "error": None}, "points": [], "clips": []}
                wall.s["order"].append(i)
            kept = {p["id"] for p in merged["points"]}
            lost = [{"point": p, "at": n} for n, p in enumerate(d["points"]) if p["id"] not in kept and p["origin"] == "ai"]
            if lost:
                d["retired"] = (d.get("retired", []) + lost)[-self.srv.RETIRED:]
            d.update({k: merged[k] for k in ("title", "hidden", "pos", "points", "clips")})
            if merged["tldr"] and (merged["tldr"] != d["summary"]["tldr"] or d["summary"]["status"] in ("none", "error")):
                d["summary"].update(status="ready", tldr=merged["tldr"], error=None)
            if d["source"] == LIB and not theirs_file and self.file(merged) != self.file(d) and os.path.exists(self.file(d)):
                os.replace(self.file(d), self.file(merged))
                d.update(path=self.file(merged), realpath=os.path.realpath(self.file(merged)), ext=merged["ext"])
            if d["source"] == LIB:
                d.update(filename=merged["filename"], ext=merged["ext"])
            if not theirs_file:
                continue
            new = d["hash"] != t["hash"] or d["missing"]
            if new:
                target = self.file(t)
                if d["source"] != LIB and not d["missing"]:
                    # a newer version came in; the file on this machine is left alone and no longer shown
                    d["superseded"] = {k: d[k] for k in ("path", "size", "mtime_ns")}
                elif d["path"] and d["source"] == LIB and d["path"] != target and os.path.exists(d["path"]):
                    os.unlink(d["path"])
                os.replace(staged[i], target)
                st = os.stat(target)
                d.update(path=target, realpath=os.path.realpath(target), source=LIB, size=st.st_size, mtime_ns=st.st_mtime_ns,
                         hash=t["hash"], lib_hash=t["hash"], missing=False, filename=t["filename"], ext=t["ext"])
            if t["preview"] and (not ours or t["preview"] != ours["preview"]):
                os.replace(staged[i + ".preview"], self.preview_path(i))
                d["lib_preview"] = {**t["preview"], "of": t["hash"]}
                shutil.rmtree(wall.ver_dir(d), ignore_errors=True)
                new = True
            if new:
                shutil.rmtree(os.path.join(wall.doc_dir(d), "clips"), ignore_errors=True)
                d.update(status="processing", error=None, rebuilt=False)
                redo.append(i)
        wall.text_cache.clear()
        wall.store.save()
        for i in redo:
            wall.queue_convert(i)
        if not older:
            self.remember(manifest["id"], theirs)
        return {"files": len(theirs), "added": added}
