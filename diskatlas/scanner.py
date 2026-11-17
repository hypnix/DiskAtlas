"""Filesystem Scanner + Storage Indexer.

Walks a tree with os.scandir (on Windows the size/date/attribute data comes straight from
FindFirstFile/FindNextFile, so no extra system call per file), writes rows in large batches into
a fresh SQLite file, and keeps only the current folder path in memory, so memory stays flat
whether the drive holds ten thousand files or ten million.

Junctions and symbolic links (name-surrogate reparse points) are recorded but never followed,
which rules out loops and double counting. Cloud placeholders (OneDrive) are other reparse
points and are walked normally; reading them is never needed because sizes come from metadata.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass, field

from . import categories as C
from . import store
from .winapi import ALLOC_MASK, FA_HIDDEN, FA_REPARSE, FA_SYSTEM, on_disk_size, set_background_priority

NAME_SURROGATE = 0x20000000
FLAG_LINK = 1        # junction / symlink, not followed
FLAG_DENIED = 2      # could not list (access denied)
FLAG_ERROR = 4       # other listing error
FLAG_HIDDEN = 8
FLAG_SYSTEM = 16

BATCH = 25000
MAX_DEPTH = 400
MAX_ERRORS_STORED = 20000

SPEED = {  # (entries between pauses, pause seconds)
    "full": (0, 0.0),
    "balanced": (4000, 0.002),
    "gentle": (600, 0.01),
}


class Cancelled(Exception):
    pass


def _long(path: str) -> str:
    """Extended-length path so folders deeper than 260 characters still list."""
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


@dataclass
class Frame:
    id: int
    parent: int
    depth: int
    name: str
    path: str
    hint: int
    mtime: float = 0.0
    ctime: float = 0.0
    attrs: int = 0
    flags: int = 0
    err: str | None = None
    subdirs: list = field(default_factory=list)
    idx: int = 0
    size: int = 0
    files: int = 0
    dirs: int = 0
    own_size: int = 0
    own_files: int = 0
    cats: list = field(default_factory=lambda: [0] * C.NCAT)


@dataclass
class Progress:
    files: int = 0
    dirs: int = 0
    bytes: int = 0
    errors: int = 0
    links: int = 0
    current: str = ""
    started: float = field(default_factory=time.time)
    phase: str = "scanning"
    expected_bytes: int = 0
    paused: bool = False

    def snapshot(self) -> dict:
        el = max(0.001, time.time() - self.started)
        pct = None
        if self.expected_bytes:
            pct = min(99.0, 100.0 * self.bytes / self.expected_bytes)
        return {"files": self.files, "dirs": self.dirs, "bytes": self.bytes, "errors": self.errors,
                "links": self.links, "current": self.current, "elapsed": el, "phase": self.phase,
                "rate": self.files / el, "pct": pct, "paused": self.paused, "expected_bytes": self.expected_bytes}


class Scanner:
    def __init__(self, con: sqlite3.Connection, root: str, *, start_id: int = 1, parent_id: int = 0,
                 depth: int | None = None, hint: int | None = None, speed: str = "balanced", background: bool = True,
                 progress: Progress | None = None):
        self.con = con
        self.root = root.rstrip("\\") + ("\\" if len(root.rstrip("\\")) == 2 else "")
        self.start_id = start_id
        self.parent_id = parent_id
        abs_hint, abs_depth = C.hint_for_path(self.root)
        self.base_depth = abs_depth if depth is None else depth
        self.base_hint = abs_hint if hint is None else hint
        self.speed = SPEED.get(speed, SPEED["balanced"])
        self.background = background
        self.p = progress or Progress()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.cancel_flag = False
        self.file_rows: list = []
        self.dir_rows: list = []
        self.err_rows: list = []
        self.errors_stored = 0
        self.next_id = start_id
        self.root_totals: Frame | None = None
        self._tick = 0

    # -- control
    def pause(self):
        self.pause_event.clear()
        self.p.paused = True

    def resume(self):
        self.pause_event.set()
        self.p.paused = False

    def cancel(self):
        self.cancel_flag = True
        self.pause_event.set()

    def _check(self):
        if not self.pause_event.is_set():
            self.pause_event.wait()
        if self.cancel_flag:
            raise Cancelled()
        every, pause = self.speed
        if every:
            self._tick += 1
            if self._tick >= every:
                self._tick = 0
                time.sleep(pause)

    # -- writing
    def _flush(self, force=False):
        if self.file_rows and (force or len(self.file_rows) >= BATCH):
            self.con.executemany("INSERT INTO files(dir,name,ext,size,mtime,ctime,atime,attrs,cat,lsize) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                 self.file_rows)
            self.file_rows.clear()
        if self.dir_rows and (force or len(self.dir_rows) >= BATCH // 5):
            self.con.executemany("INSERT INTO dirs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", self.dir_rows)
            self.dir_rows.clear()
        if self.err_rows and (force or len(self.err_rows) >= 1000):
            self.con.executemany("INSERT INTO errors VALUES(?,?)", self.err_rows)
            self.err_rows.clear()

    def _error(self, path: str, msg: str):
        self.p.errors += 1
        if self.errors_stored < MAX_ERRORS_STORED:
            self.errors_stored += 1
            self.err_rows.append((path, msg))

    # -- walking
    def _open(self, fr: Frame):
        """List one folder: record its files, queue its subfolders."""
        self.p.current = fr.path
        rel_depth = fr.depth  # absolute depth from the drive root
        try:
            it = os.scandir(_long(fr.path))
        except PermissionError as e:
            fr.flags |= FLAG_DENIED
            fr.err = "Access denied"
            self._error(fr.path, f"Access denied ({e.winerror or ''})")
            return
        except OSError as e:
            fr.flags |= FLAG_ERROR
            fr.err = e.strerror or str(e)
            self._error(fr.path, fr.err)
            return
        hint = fr.hint
        rows = self.file_rows
        cats = fr.cats
        fid = fr.id
        with it:
            while True:
                try:
                    entry = next(it)
                except StopIteration:
                    break
                except OSError as e:
                    fr.flags |= FLAG_ERROR
                    fr.err = "Listing stopped early: " + (e.strerror or str(e))
                    self._error(fr.path, fr.err)
                    break
                self._check()
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError as e:
                    self._error(os.path.join(fr.path, entry.name), e.strerror or str(e))
                    continue
                attrs = st.st_file_attributes
                if attrs & 0x10:  # directory
                    if attrs & FA_REPARSE and (getattr(st, "st_reparse_tag", 0) & NAME_SURROGATE or entry.is_junction()
                                               or entry.is_symlink()):
                        self._record_link(fr, entry, st)
                        continue
                    fr.subdirs.append((entry.name, st.st_mtime, getattr(st, "st_birthtime", st.st_ctime), attrs))
                    continue
                name = entry.name
                ext = C.split_ext(name)
                cat = C.categorize(name, ext, hint, rel_depth)
                size = st.st_size
                lsize = None
                if attrs & ALLOC_MASK:
                    # sparse, compressed and cloud files: count the space really used on disk
                    alloc = on_disk_size(_long(os.path.join(fr.path, name)))
                    if alloc is not None and alloc != size:
                        lsize, size = size, alloc
                rows.append((fid, name, ext, size, st.st_mtime, getattr(st, "st_birthtime", st.st_ctime), st.st_atime, attrs, cat, lsize))
                fr.own_size += size
                fr.own_files += 1
                cats[cat] += size
                self.p.files += 1
                self.p.bytes += size
        fr.size = fr.own_size
        fr.files = fr.own_files
        if len(rows) >= BATCH:
            self._flush()

    def _record_link(self, fr: Frame, entry, st):
        self.p.links += 1
        did = self.next_id
        self.next_id += 1
        path = os.path.join(fr.path, entry.name)
        target = ""
        try:
            target = os.readlink(_long(path))
            if target.startswith("\\\\?\\"):
                target = target[4:]
        except OSError:
            pass
        self.dir_rows.append((did, fr.id, did, fr.depth + 1, entry.name, path, 0, 0, 0, 0, 0, st.st_mtime,
                              getattr(st, "st_birthtime", st.st_ctime), st.st_file_attributes, FLAG_LINK, None,
                              ("Link to " + target) if target else "Junction/symlink (not followed)"))
        fr.dirs += 1

    def _make_frame(self, parent: Frame | None, name: str, path: str, mtime, ctime, attrs) -> Frame:
        did = self.next_id
        self.next_id += 1
        if parent is None:
            depth, hint, pid = self.base_depth, self.base_hint, self.parent_id
        else:
            depth = parent.depth + 1
            hint = C.dir_hint(parent.hint, name, depth, parent.name)
            pid = parent.id
        fr = Frame(id=did, parent=pid, depth=depth, name=name, path=path, hint=hint, mtime=mtime, ctime=ctime, attrs=attrs)
        if attrs & FA_HIDDEN:
            fr.flags |= FLAG_HIDDEN
        if attrs & FA_SYSTEM:
            fr.flags |= FLAG_SYSTEM
        self.p.dirs += 1
        return fr

    def _close(self, fr: Frame, parent: Frame | None):
        self.dir_rows.append((fr.id, fr.parent, self.next_id - 1, fr.depth, fr.name, fr.path, fr.size, fr.files, fr.dirs,
                              fr.own_size, fr.own_files, fr.mtime, fr.ctime, fr.attrs, fr.flags,
                              json.dumps(fr.cats, separators=(",", ":")), fr.err))
        if parent is not None:
            parent.size += fr.size
            parent.files += fr.files
            parent.dirs += fr.dirs + 1
            pc = parent.cats
            for i, v in enumerate(fr.cats):
                if v:
                    pc[i] += v
        if len(self.dir_rows) >= BATCH // 5:
            self._flush()

    def run(self) -> Frame:
        if self.background:
            set_background_priority(True)
        try:
            try:
                st = os.stat(_long(self.root))
                mtime, ctime, attrs = st.st_mtime, getattr(st, "st_birthtime", st.st_ctime), st.st_file_attributes
            except OSError:
                mtime = ctime = 0.0
                attrs = 0x10
            name = self.root.rstrip("\\").split("\\")[-1] if len(self.root.rstrip("\\")) > 2 else self.root.rstrip("\\")
            path = self.root if len(self.root.rstrip("\\")) == 2 else self.root.rstrip("\\")
            root_fr = self._make_frame(None, name, path, mtime, ctime, attrs)
            self._open(root_fr)
            stack = [root_fr]
            while stack:
                fr = stack[-1]
                if fr.idx < len(fr.subdirs) and fr.depth - self.base_depth < MAX_DEPTH:
                    sname, smt, sct, sattrs = fr.subdirs[fr.idx]
                    fr.idx += 1
                    child = self._make_frame(fr, sname, os.path.join(fr.path, sname), smt, sct, sattrs)
                    self._open(child)
                    stack.append(child)
                    continue
                fr.subdirs = []
                stack.pop()
                self._close(fr, stack[-1] if stack else None)
            self._flush(force=True)
            self.con.commit()
            self.root_totals = root_fr
            return root_fr
        finally:
            if self.background:
                set_background_priority(False)


# ---------------------------------------------------------------- post-processing

def build_indexes(con: sqlite3.Connection):
    con.executescript(SCAN_INDEXES_SQL)


SCAN_INDEXES_SQL = store.SCAN_INDEXES


def compute_stats(con: sqlite3.Connection):
    """Precompute category, extension and histogram tables so dashboards never scan millions of rows."""
    con.execute("DELETE FROM cat_stats")
    con.execute("DELETE FROM ext_stats")
    con.execute("DELETE FROM hist")
    # categories: totals, folder counts and the folder holding the most bytes of that category
    acc: dict[int, list] = {}
    for cat, d, s, n in con.execute("SELECT cat, dir, SUM(size), COUNT(*) FROM files GROUP BY cat, dir"):
        a = acc.setdefault(cat, [0, 0, 0, None, 0])
        a[0] += s
        a[1] += n
        a[2] += 1
        if a[3] is None or s > a[4]:
            a[3], a[4] = d, s
    largest = {row[0]: (row[1], row[2]) for row in con.execute("SELECT cat, id, MAX(size) FROM files GROUP BY cat")}
    for cat, (s, n, folders, ld, lds) in acc.items():
        lf, lfs = largest.get(cat, (None, 0))
        con.execute("INSERT INTO cat_stats VALUES(?,?,?,?,?,?,?,?)", (cat, s, n, folders, lf, lfs, ld, lds))
    # extensions with their dominant category
    dom: dict[str, tuple[int, int]] = {}
    for ext, cat, s in con.execute("SELECT ext, cat, SUM(size) FROM files GROUP BY ext, cat"):
        if ext not in dom or s > dom[ext][1]:
            dom[ext] = (cat, s)
    rows = []
    for ext, s, n, mx in con.execute("SELECT ext, SUM(size), COUNT(*), MAX(size) FROM files GROUP BY ext"):
        rows.append((ext, s, n, mx, dom.get(ext, (C.UNCAT, 0))[0]))
    con.executemany("INSERT INTO ext_stats VALUES(?,?,?,?,?)", rows)
    # histograms: size ranges and modification age (years ago, by calendar year)
    con.execute(f"""INSERT INTO hist SELECT 'size', {SIZE_BUCKET_SQL} AS b, SUM(size), COUNT(*) FROM files GROUP BY b""")
    con.execute("""INSERT INTO hist SELECT 'year', CAST(strftime('%Y', mtime, 'unixepoch') AS INTEGER) AS b, SUM(size), COUNT(*)
                   FROM files WHERE mtime > 0 GROUP BY b""")
    con.execute(f"""INSERT INTO hist SELECT 'age', {AGE_BUCKET_SQL} AS b, SUM(size), COUNT(*) FROM files GROUP BY b""")
    con.commit()


SIZE_EDGES = [0, 1024, 64 * 1024, 1024 ** 2, 16 * 1024 ** 2, 128 * 1024 ** 2, 1024 ** 3, 4 * 1024 ** 3, 16 * 1024 ** 3]
SIZE_LABELS = ["< 1 KB", "1-64 KB", "64 KB-1 MB", "1-16 MB", "16-128 MB", "128 MB-1 GB", "1-4 GB", "4-16 GB", "> 16 GB"]
SIZE_BUCKET_SQL = "CASE " + " ".join(
    f"WHEN size < {SIZE_EDGES[i + 1]} THEN {i}" for i in range(len(SIZE_EDGES) - 1)) + f" ELSE {len(SIZE_EDGES) - 1} END"
AGE_DAYS = [7, 30, 90, 365, 730, 1825]
AGE_LABELS = ["< 1 week", "1-4 weeks", "1-3 months", "3-12 months", "1-2 years", "2-5 years", "> 5 years"]
AGE_BUCKET_SQL = "CASE " + " ".join(
    f"WHEN mtime > strftime('%s','now') - {d * 86400} THEN {i}" for i, d in enumerate(AGE_DAYS)) + f" ELSE {len(AGE_DAYS)} END"


def cat_totals(con: sqlite3.Connection) -> list[int]:
    out = [0] * C.NCAT
    for cat, s in con.execute("SELECT cat, size FROM cat_stats"):
        out[cat] = s
    return out


def subtree_rescan(old_con: sqlite3.Connection, new_con: sqlite3.Connection, old_db_path: str, dir_id: int,
                   speed: str, background: bool, progress: Progress, scanner_holder: list) -> Frame:
    """Rescan one folder of an existing snapshot into a new snapshot, copying everything else.

    Rows before the folder keep their ids, the rescanned folder is written fresh starting at its old
    id, and rows after it are copied with their ids shifted, so the depth-first id ranges stay valid.
    Ancestors get the size difference applied.
    """
    row = old_con.execute("SELECT id, parent, last, depth, name, path, size, files, dirs, cats FROM dirs WHERE id=?",
                          (dir_id,)).fetchone()
    if row is None:
        raise ValueError("Folder not found in scan")
    rid, rparent, rlast, rdepth, rname, rpath = row[0], row[1], row[2], row[3], row[4], row[5]
    old_size, old_files, old_dirs = row[6], row[7], row[8]
    old_cats = json.loads(row[9]) if row[9] else [0] * C.NCAT
    progress.phase = "copying"
    new_con.execute("ATTACH DATABASE ? AS old", (old_db_path,))
    new_con.execute("INSERT INTO meta SELECT * FROM old.meta")
    new_con.execute("INSERT INTO dirs SELECT * FROM old.dirs WHERE id < ?", (rid,))
    new_con.execute("INSERT INTO files(dir,name,ext,size,mtime,ctime,atime,attrs,cat,hash,lsize) "
                    "SELECT dir,name,ext,size,mtime,ctime,atime,attrs,cat,hash,lsize FROM old.files WHERE dir < ?", (rid,))
    new_con.commit()
    progress.phase = "scanning"
    hint, _ = C.hint_for_path(rpath)
    sc = Scanner(new_con, rpath, start_id=rid, parent_id=rparent, depth=rdepth, hint=hint, speed=speed,
                 background=background, progress=progress)
    scanner_holder.append(sc)
    root = sc.run()
    new_last = sc.next_id - 1
    delta = new_last - rlast
    progress.phase = "copying"
    new_con.execute("""INSERT INTO dirs SELECT id+?1, CASE WHEN parent > ?2 THEN parent+?1 ELSE parent END, last+?1, depth,
                       name, path, size, files, dirs, own_size, own_files, mtime, ctime, attrs, flags, cats, err
                       FROM old.dirs WHERE id > ?2""", (delta, rlast))
    new_con.execute("INSERT INTO files(dir,name,ext,size,mtime,ctime,atime,attrs,cat,hash,lsize) "
                    "SELECT dir+?, name,ext,size,mtime,ctime,atime,attrs,cat,hash,lsize FROM old.files WHERE dir > ?", (delta, rlast))
    new_con.execute("INSERT INTO errors SELECT * FROM old.errors WHERE path NOT LIKE ? ESCAPE '\\'",
                    (rpath.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",))
    new_con.commit()
    new_con.execute("DETACH DATABASE old")
    # apply differences up the ancestor chain
    d_size, d_files, d_dirs = root.size - old_size, root.files - old_files, root.dirs - old_dirs
    d_cats = [a - b for a, b in zip(root.cats, old_cats)]
    pid = rparent
    while pid:
        r = new_con.execute("SELECT parent, cats FROM dirs WHERE id=?", (pid,)).fetchone()
        if r is None:
            break
        cats = json.loads(r[1]) if r[1] else [0] * C.NCAT
        cats = [a + b for a, b in zip(cats, d_cats)]
        new_con.execute("UPDATE dirs SET size=size+?, files=files+?, dirs=dirs+?, last=last+?, cats=? WHERE id=?",
                        (d_size, d_files, d_dirs, delta, json.dumps(cats, separators=(",", ":")), pid))
        pid = r[0]
    new_con.commit()
    return root
