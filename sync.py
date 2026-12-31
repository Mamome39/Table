"""Keeps one workspace on several machines through a private git repository.

data/workspace is the git work tree and the only thing that is shared:
    docs/<id>.json       title, place, points, notes, clips, ink and summary of one document
    files/<id>.<ext>     a copy of the document itself
    previews/<id>.pdf    the pages made from a non-PDF, so clips line up on every machine
Sources, paths and caches stay local. Two edited copies are merged item by item against their common ancestor.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

LIB = "library"  # the "source" of a document that lives in the workspace, not in a folder of this machine
MAX_FILE = 95 * 1024 * 1024  # GitHub refuses files over 100 MB
QUIET = float(os.environ.get("PAPER_WALL_SYNC_QUIET") or 15)   # push this long after the last change
EVERY = float(os.environ.get("PAPER_WALL_SYNC_EVERY") or 120)  # look for changes from other machines
DIRS = ("docs", "files", "previews")


class SyncError(Exception):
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
        mine = [p for p in mine if not fresh(p)]  # both machines summarised it: one summary is enough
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


# ---------------------------------------------------------------- git

def public_on_github(url):
    m = re.match(r"(?:https://(?:[^/@]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    if not m:
        return False
    try:
        with urllib.request.urlopen(f"https://api.github.com/repos/{m[1]}/{m[2]}", timeout=15) as r:
            return not json.load(r).get("private", False)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False  # private, or not there: git will tell
        raise SyncError("GitHub could not confirm that this repository is private. Try again in a while.")
    except (OSError, ValueError):
        raise SyncError("Could not reach GitHub to check that this repository is private.")


def sha_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Sync:
    def __init__(self, wall, srv):
        self.wall, self.srv = wall, srv
        self.dir = os.path.join(wall.data, "workspace")
        self.tmp = os.path.join(wall.data, "sync-tmp")
        self.lock = threading.Lock()
        self.state, self.error, self.at, self.too_big = "ok", None, None, []
        self.kick = threading.Event()
        self.synced_rev = None

    @property
    def url(self):
        return (self.wall.s.get("sync") or {}).get("url")

    def status(self):
        if not self.url:
            return {"on": False}
        return {"on": True, "state": self.state, "error": self.error, "at": self.at, "too_big": self.too_big}

    @staticmethod
    def name(d):
        ext = d["ext"] if re.fullmatch(r"[\w~+-]{1,16}", d["ext"]) else ""
        return d["id"] + ("." + ext if ext else "")

    def file(self, d):
        return os.path.join(self.dir, "files", self.name(d))

    def preview_path(self, i):
        return os.path.join(self.dir, "previews", i + ".pdf")

    def preview(self, d):
        """(pdf, pixel width) shared for exactly this version of a document, or None."""
        p = d.get("lib_preview")
        if p and d.get("lib_hash") == d["hash"] and os.path.exists(self.preview_path(d["id"])):
            return self.preview_path(d["id"]), p["px"]
        return None

    def git(self, *args, ok=(0,), timeout=120, **kw):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_TERMINAL_PROMPT="0", LC_ALL="C", GIT_SSH_COMMAND="ssh -o BatchMode=yes")
        name = "Paper Wall"
        cmd = ["git", "-c", f"user.name={name}", "-c", "user.email=paper-wall@localhost", "-c", "commit.gpgsign=false",
               "-c", "core.hooksPath=/dev/null", "-c", "core.excludesFile=/dev/null", "-c", "core.autocrlf=false",
               "-c", "core.symlinks=false", "-c", "gc.autoDetach=false", *args]
        kw.setdefault("stdout", subprocess.PIPE)
        if "input" not in kw:
            kw["stdin"] = subprocess.DEVNULL
        try:
            r = subprocess.run(cmd, cwd=self.dir, env=env, stderr=subprocess.PIPE, timeout=timeout, **kw)
        except FileNotFoundError:
            raise SyncError("git is not installed.")
        except subprocess.TimeoutExpired:
            raise SyncError("The repository took too long to answer.")
        if ok is not None and r.returncode not in ok:
            lines = [x for x in r.stderr.decode("utf-8", "replace").splitlines() if x.strip()]
            said = next((x for x in lines if x.startswith(("fatal:", "error:", "remote:", "ERROR:"))), lines[-1] if lines else "git failed")
            raise SyncError(re.sub(r"//[^/@\s]+@", "//", said)[:300])
        return r

    # -- setting up

    def connect(self, url):
        url = url.strip()
        if not re.match(r"(https://|ssh://|file:///|/|[\w.-]+@[\w.-]+:)", url):
            raise SyncError("Use the address of a git repository, like git@github.com:you/my-wall.git")
        if public_on_github(url):
            raise SyncError("That repository is public: everyone could read your files and notes. Use a private one.")
        with self.lock:
            for sub in DIRS:
                os.makedirs(os.path.join(self.dir, sub), exist_ok=True)
            if not os.path.isdir(os.path.join(self.dir, ".git")):
                self.git("init", "-q")
                self.git("symbolic-ref", "HEAD", "refs/heads/main")
            self.git("ls-remote", url)
            if self.git("remote", "get-url", "origin", ok=None).returncode:
                self.git("remote", "add", "origin", url)
            else:
                self.git("remote", "set-url", "origin", url)
                self.git("update-ref", "-d", "refs/remotes/origin/main", ok=None)
        with self.wall.lock:
            self.wall.s["sync"] = {"url": url}
            self.wall.store.save()
        self.request()

    def disconnect(self):
        with self.lock, self.wall.lock:
            self.wall.s["sync"] = None
            self.wall.store.save()

    def request(self):
        self.state = "running"
        self.kick.set()

    # -- running

    def loop(self):
        stale = os.path.join(self.dir, ".git", "index.lock")
        if os.path.exists(stale):
            os.unlink(stale)  # we hold the data folder, so no other git is at work here
        seen, changed, tried = None, 0, -EVERY
        while not self.wall.stop.is_set():
            asked = self.kick.wait(min(1, QUIET))
            if not self.url:
                self.kick.clear()
                continue
            now, rev = time.monotonic(), self.wall.s["rev"]
            if rev != seen:
                seen, changed = rev, now
            due = rev != self.synced_rev and now - changed >= QUIET and (self.state != "error" or now - tried >= EVERY)
            if not (asked or due or now - tried >= EVERY):
                continue
            tried = now
            self.kick.clear()
            try:
                self.state = "running"
                with self.lock:
                    for attempt in range(4):
                        if self.once():
                            break
                    else:
                        raise SyncError("Another machine keeps syncing at the same moment. Trying again later.")
                self.state, self.error, self.at = "ok", None, int(time.time())
            except Busy:
                time.sleep(0.5)
                self.kick.set()
            except SyncError as e:
                self.state, self.error = "error", str(e)
                self.srv.log("sync:", e)
            except Exception as e:
                self.state, self.error = "error", "Syncing failed. See data/server.log."
                self.srv.log("sync failed:", repr(e))

    def rev_of(self, name):
        r = self.git("rev-parse", "-q", "--verify", name + "^{commit}", ok=None)
        return r.stdout.decode().strip() if r.returncode == 0 else None

    def read(self, rev):
        """{id: document} at one commit."""
        if not rev:
            return {}
        names = [n for n in self.git("ls-tree", "-r", "--name-only", rev, "docs/").stdout.decode().split("\n")
                 if re.fullmatch(r"docs/[0-9a-f]{16}\.json", n)]
        if not names:
            return {}
        raw = self.git("cat-file", "--batch", input="".join(f"{rev}:{n}\n" for n in names).encode()).stdout
        out, at = {}, 0
        for n in names:
            end = raw.index(b"\n", at)
            size = int(raw[at:end].split()[2])
            i = n[5:21]
            try:
                out[i] = self.valid(i, json.loads(raw[end + 1:end + 1 + size]))
            except (ValueError, KeyError, TypeError, AttributeError, self.srv.ApiError) as e:
                raise SyncError(f"{n} in the repository is not readable ({e!r}). Nothing was changed.")
            at = end + 1 + size + 1
        return out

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
        """What the other machines get to know about a document."""
        clean = self.srv.clean
        return json.loads(json.dumps({
            "id": d["id"], "filename": clean(d["filename"]), "ext": self.name(d)[17:], "hash": d.get("lib_hash") or d["hash"],
            "file": bool(d.get("lib_hash")) and os.path.exists(self.file(d)), "preview": d.get("lib_preview"),
            "title": d["title"], "hidden": d["hidden"], "pos": d.get("pos"), "tldr": d["summary"]["tldr"] or None,
            "points": d["points"], "clips": d["clips"]}))

    def idle(self):
        """Call with the wall locked."""
        docs = [d for d in self.wall.s["docs"].values() if not d["removed"]]
        if self.wall.converting or any(d["status"] == "processing" and not d["missing"] for d in docs):
            raise Busy
        return docs

    def once(self):
        """One round. True when both sides match, False when another machine pushed in between."""
        wall = self.wall
        with wall.lock:
            self.idle()
        self.git("fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*", timeout=1800)
        head, remote = self.rev_of("HEAD"), self.rev_of("refs/remotes/origin/main")
        base = None
        if head and remote:
            base = self.git("merge-base", head, remote, ok=(0, 1)).stdout.decode().split("\n")[0] or None
        theirs, common = self.read(remote), self.read(base)
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.makedirs(self.tmp)
        try:
            with wall.scan_lock, wall.lock:
                self.idle()
                self.adopt_ids(theirs)
            mine = self.stage_ours()
            other = self.stage_theirs(theirs, common, remote)
            with wall.scan_lock, wall.lock:
                self.idle()
                self.apply(theirs, common, mine, other)
                self.synced_rev = wall.s["rev"]
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)
        return self.publish(head, remote)

    def adopt_ids(self, theirs):
        """The same file, added on two machines before they met, becomes one document."""
        wall, docs = self.wall, self.wall.s["docs"]
        for i, d in list(docs.items()):
            if i in theirs or d["removed"] or d.get("lib_hash"):
                continue
            j = next((j for j, t in theirs.items() if t["hash"] == d["hash"] and j not in docs), None)
            if not j:
                continue
            if i in wall.summarizing:
                raise Busy
            docs[j] = docs.pop(i)
            d["id"] = j
            wall.s["order"] = [j if x == i else x for x in wall.s["order"]]
            shutil.rmtree(os.path.join(wall.data, "cache", j), ignore_errors=True)
            if os.path.isdir(os.path.join(wall.data, "cache", i)):
                os.rename(os.path.join(wall.data, "cache", i), os.path.join(wall.data, "cache", j))
            wall.text_cache.clear()
            wall.store.save()

    def stage_ours(self):
        """Copy files that are new or changed on this machine; the originals are only read."""
        with self.wall.lock:
            docs = json.loads(json.dumps(self.idle()))
        out, big = {}, []
        for d in docs:
            if d["missing"]:
                continue
            got = {}
            if d.get("lib_hash") != d["hash"]:
                try:
                    if os.path.getsize(d["path"]) > MAX_FILE:
                        big.append(self.srv.clean(d["filename"]))
                        continue
                    if os.path.realpath(d["path"]) != os.path.realpath(self.file(d)):
                        got["file"] = os.path.join(self.tmp, "o-" + d["id"])
                        shutil.copyfile(d["path"], got["file"])
                    if sha_of(got.get("file") or d["path"]) != d["hash"]:
                        raise Busy  # being written right now
                except OSError:
                    continue
                got["hash"] = d["hash"]
            meta = self.wall.meta(d)
            if d["ext"] != "pdf" and meta and meta["pdf"] and (got or not d.get("lib_preview")) \
                    and os.path.getsize(meta["pdf"]) <= MAX_FILE:
                got["preview"] = os.path.join(self.tmp, "op-" + d["id"])
                shutil.copyfile(meta["pdf"], got["preview"])
                got["info"] = {"sha": sha_of(got["preview"]), "px": meta.get("px_width") or 0}
            if got:
                out[d["id"]] = got
        self.too_big = big
        return out

    def extract(self, rev, name, sha, to):
        with open(to, "wb") as f:
            self.git("cat-file", "blob", f"{rev}:{name}", stdout=f, timeout=600)
        if sha_of(to) != sha:
            raise SyncError(f"{name} in the repository does not match its description. Nothing was changed.")
        return to

    def stage_theirs(self, theirs, common, rev):
        with self.wall.lock:
            have = {i: (d.get("lib_hash"), d.get("lib_preview"), os.path.exists(self.file(d)), os.path.exists(self.preview_path(i)))
                    for i, d in self.wall.s["docs"].items()}
        out = {}
        for i, t in theirs.items():
            lib, pre, has_file, has_pre = have.get(i, (None, None, False, False))
            got = {}
            if t["file"] and (lib != t["hash"] or not has_file):
                got["file"] = self.extract(rev, "files/" + self.name(t), t["hash"], os.path.join(self.tmp, "t-" + i))
            if t["preview"] and (pre != t["preview"] or not has_pre):
                got["preview"] = self.extract(rev, f"previews/{i}.pdf", t["preview"]["sha"], os.path.join(self.tmp, "tp-" + i))
            out[i] = got
        return out

    def apply(self, theirs, common, mine, other):
        """Merge into the wall and write the work tree. Wall and scanner are locked."""
        wall, docs = self.wall, self.wall.s["docs"]
        dirty, redo = False, []
        for i in list(dict.fromkeys([*docs, *sorted(theirs, key=lambda k: theirs[k]["filename"].casefold())])):
            d, t, m, got = docs.get(i), theirs.get(i), mine.get(i, {}), other.get(i, {})
            was = json.dumps(d, sort_keys=True)
            if d and not t and (d["removed"] or not (m.get("hash") or d.get("lib_hash"))):
                continue  # never shared: off the wall, too large or not readable
            old_file = self.file(d) if d else None
            if d:
                ours = self.shared(d)
                if m.get("hash"):
                    ours.update(hash=m["hash"], preview=m.get("info"), file=True)
                elif m.get("info"):
                    ours["preview"] = m["info"]
                elif t and not d.get("lib_hash"):
                    ours.update(hash=common.get(i, t)["hash"], preview=None, file=False)  # we have no copy to offer
                merged = merge_doc(common.get(i), ours, t) if t else ours
                from_them = bool(t) and (takes_theirs(common.get(i) or {}, ours, t) or not (ours["file"] or m.get("hash")))
                if from_them:
                    merged.update({k: t[k] for k in ("hash", "preview", "file", "ext")})
            else:
                merged, from_them = t, True
                d = docs[i] = {"id": i, "path": "", "realpath": "", "source": LIB, "hash": "", "size": -1, "mtime_ns": -1,
                               "auto_title": "", "pages": 0, "status": "processing", "error": None, "missing": True,
                               "removed": False, "rebuilt": False, "filename": t["filename"], "ext": t["ext"],
                               "summary": {"status": "none", "tldr": "", "error": None}, "points": [], "clips": []}
                wall.s["order"].append(i)
            staged = got if from_them else m
            new_preview = merged["preview"] != d.get("lib_preview") or merged["hash"] != d.get("lib_hash")
            target = self.file(merged)
            if staged.get("file"):
                os.replace(staged["file"], target)
            elif old_file and old_file != target and os.path.exists(old_file):
                os.replace(old_file, target)
            if old_file and old_file != target and os.path.exists(old_file):
                os.unlink(old_file)
            if staged.get("preview"):
                os.replace(staged["preview"], self.preview_path(i))
            elif not merged["preview"] and os.path.exists(self.preview_path(i)):
                os.unlink(self.preview_path(i))

            # the wall's own record
            kept = {p["id"] for p in merged["points"]}
            lost = [{"point": p, "at": n} for n, p in enumerate(d["points"]) if p["id"] not in kept and p["origin"] == "ai"]
            if lost:
                d["retired"] = (d.get("retired", []) + lost)[-self.srv.RETIRED:]
            d.update({k: merged[k] for k in ("title", "hidden", "pos", "points", "clips")})
            if merged["tldr"] is not None:
                if merged["tldr"] != d["summary"]["tldr"] or d["summary"]["status"] in ("none", "error"):
                    d["summary"].update(status="ready", tldr=merged["tldr"], error=None)
            in_lib = d["source"] == LIB
            if in_lib:
                d.update(filename=merged["filename"], ext=merged["ext"])
            d.update(lib_hash=merged["hash"] if merged["file"] else None, lib_preview=merged["preview"])
            if from_them and merged["file"] and not d["removed"] and (d["hash"] != merged["hash"] or d["missing"] or in_lib):
                if not in_lib and not d["missing"] and d["hash"] != merged["hash"]:
                    # a newer version came in; the file on this machine is left alone and no longer shown
                    d["superseded"] = {k: d[k] for k in ("path", "size", "mtime_ns")}
                st = os.stat(target)
                changed = d["hash"] != merged["hash"]
                d.update(path=target, realpath=os.path.realpath(target), source=LIB, size=st.st_size, mtime_ns=st.st_mtime_ns,
                         hash=merged["hash"], missing=False, filename=merged["filename"], ext=merged["ext"])
                if changed:
                    redo.append(i)
            elif in_lib and os.path.exists(target) and d["path"] != target:
                d.update(path=target, realpath=os.path.realpath(target))
            if from_them and new_preview and i not in redo and merged["preview"] and not d["removed"] and not d["missing"]:
                shutil.rmtree(wall.ver_dir(d), ignore_errors=True)
                redo.append(i)
            if i in redo:
                shutil.rmtree(os.path.join(wall.doc_dir(d), "clips"), ignore_errors=True)
                d.update(status="processing", error=None)
            elif d["missing"] and not d["path"]:
                d.update(status="error", error="This file is too large to sync. It is on another machine.")
            dirty |= json.dumps(d, sort_keys=True) != was
            text = json.dumps({**merged, "file": bool(merged["file"])}, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
            path = os.path.join(self.dir, "docs", i + ".json")
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(path + ".tmp", path)
        if dirty:
            wall.text_cache.clear()
            wall.store.save()
        for i in redo:
            wall.queue_convert(i)

    def publish(self, head, remote):
        # never let a file that went astray here disappear from the repository
        for i, d in self.read_tree().items():
            for name, want in (("files/" + self.name(d), d["file"]), (f"previews/{i}.pdf", d["preview"])):
                if want and not os.path.exists(os.path.join(self.dir, name)):
                    raise SyncError(f"{name} is missing from the workspace folder. Nothing was sent.")
        if remote or head:
            self.git("read-tree", remote or head)
        full = [s for s in DIRS if os.listdir(os.path.join(self.dir, s))]
        if full:
            self.git("add", "-A", "-f", "--", *full, timeout=1800)
        tree = self.git("write-tree").stdout.decode().strip()
        commit = head
        if remote and tree == self.git("rev-parse", remote + "^{tree}").stdout.decode().strip():
            commit = remote
        elif not head or remote not in (None, head) or tree != self.git("rev-parse", head + "^{tree}").stdout.decode().strip():
            parents = [p for p in dict.fromkeys((head, remote)) if p]
            if len(parents) == 2 and self.git("merge-base", "--is-ancestor", head, remote, ok=(0, 1)).returncode == 0:
                parents = [remote]
            commit = self.git("commit-tree", tree, *[a for p in parents for a in ("-p", p)], "-m", "Update").stdout.decode().strip()
        if commit != remote:
            r = self.git("push", "-q", "origin", f"{commit}:refs/heads/main", ok=None, timeout=3600)
            if r.returncode:
                said = r.stderr.decode("utf-8", "replace")
                if "fetch first" in said or "non-fast-forward" in said or "cannot lock ref" in said:
                    # keep what we merged as our side, so the next round starts from it
                    self.git("update-ref", "refs/heads/main", commit)
                    return False
                self.git("push", "-q", "origin", f"{commit}:refs/heads/main", timeout=3600)  # again, for its message
        self.git("update-ref", "refs/heads/main", commit)
        return True

    def read_tree(self):
        out = {}
        for n in os.listdir(os.path.join(self.dir, "docs")):
            if re.fullmatch(r"[0-9a-f]{16}\.json", n):
                with open(os.path.join(self.dir, "docs", n), encoding="utf-8") as f:
                    out[n[:16]] = json.load(f)
        return out
