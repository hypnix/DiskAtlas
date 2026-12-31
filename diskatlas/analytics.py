"""Storage Analytics Engine + Search Engine: every read query the interface makes."""
from __future__ import annotations

import json
import os
import re
import time

from . import categories as C
from . import store
from .paths import long
from .scanner import AGE_LABELS, SIZE_BUCKET_SQL, SIZE_LABELS, AGE_BUCKET_SQL
from .winapi import FA_HIDDEN, FA_SYSTEM, attr_names


def join_path(dpath: str, name: str) -> str:
    return dpath + name if dpath.endswith("\\") else dpath + "\\" + name


def file_dict(r, with_path=True) -> dict:
    d = {"id": r["id"], "type": "file", "name": r["name"], "ext": r["ext"], "size": r["size"], "mtime": r["mtime"],
         "ctime": r["ctime"], "atime": r["atime"], "attrs": r["attrs"], "cat": r["cat"], "dir": r["dir"]}
    if with_path and "dpath" in r.keys():
        d["path"] = join_path(r["dpath"], r["name"])
        d["folder"] = r["dpath"]
    if "hash" in r.keys():
        d["hash"] = r["hash"]
    if "lsize" in r.keys() and r["lsize"] is not None:
        d["lsize"] = r["lsize"]  # logical size when it differs from the space used on disk
    return d


def dir_dict(r) -> dict:
    keys = r.keys()
    d = {"id": r["id"], "type": "dir", "name": r["name"], "path": r["path"], "size": r["size"], "files": r["files"],
         "dirs": r["dirs"], "mtime": r["mtime"], "flags": r["flags"], "parent": r["parent"], "last": r["last"],
         "depth": r["depth"]}
    if "own_size" in keys:
        d["own_size"] = r["own_size"]
        d["own_files"] = r["own_files"]
    if "cats" in keys and r["cats"]:
        d["cats"] = json.loads(r["cats"])
    if "err" in keys:
        d["err"] = r["err"]
    if "ctime" in keys:
        d["ctime"] = r["ctime"]
        d["attrs"] = r["attrs"]
    return d


def root_dir(con):
    return con.execute("SELECT * FROM dirs WHERE id=(SELECT MIN(id) FROM dirs)").fetchone()


def get_dir(con, dir_id=None, path=None):
    if path:
        p = path.rstrip("\\") if len(path.rstrip("\\")) > 2 else path.rstrip("\\") + "\\"
        return con.execute("SELECT * FROM dirs WHERE path=?", (p,)).fetchone() or _find_dir(con, p)
    if dir_id:
        return con.execute("SELECT * FROM dirs WHERE id=?", (dir_id,)).fetchone()
    return root_dir(con)


def _find_dir(con, path: str):
    """Case-insensitive lookup: walk down folder by folder, because the path index is case-sensitive."""
    r = root_dir(con)
    if r is None:
        return None
    base, want = r["path"].rstrip("\\").lower(), path.rstrip("\\").lower()
    if want != base and not want.startswith(base + "\\"):
        return None
    for part in want[len(base):].strip("\\").split("\\"):
        if not part:
            continue
        nxt = con.execute("SELECT * FROM dirs WHERE parent=? AND name=? COLLATE NOCASE", (r["id"], part)).fetchone()
        if nxt is None and not part.isascii():  # SQLite only folds A-Z
            hit = next((x[0] for x in con.execute("SELECT id, name FROM dirs WHERE parent=?", (r["id"],)) if x[1].lower() == part), None)
            nxt = con.execute("SELECT * FROM dirs WHERE id=?", (hit,)).fetchone() if hit else None
        if nxt is None:
            return None
        r = nxt
    return r


def breadcrumbs(con, row) -> list[dict]:
    out = []
    r = row
    guard = 0
    while r is not None and guard < 500:
        out.append({"id": r["id"], "name": r["name"], "size": r["size"]})
        if not r["parent"]:
            break
        r = con.execute("SELECT id, name, size, parent FROM dirs WHERE id=?", (r["parent"],)).fetchone()
        guard += 1
    return list(reversed(out))


def dir_info(scan_id: int, dir_id=None, path=None) -> dict:
    con = store.scan_db(scan_id)
    r = get_dir(con, dir_id, path)
    if r is None:
        raise KeyError("Folder not in this scan")
    d = dir_dict(r)
    d["crumbs"] = breadcrumbs(con, r)
    root = root_dir(con)
    d["root_size"] = root["size"]
    d["errors_inside"] = con.execute("SELECT COUNT(*) FROM dirs WHERE id BETWEEN ? AND ? AND flags & 6",
                                     (r["id"], r["last"])).fetchone()[0]
    d["links_inside"] = con.execute("SELECT COUNT(*) FROM dirs WHERE id BETWEEN ? AND ? AND flags & 1",
                                    (r["id"], r["last"])).fetchone()[0]
    return d


SORTS = {"size": "size", "name": "name COLLATE NOCASE", "mtime": "mtime", "ext": "ext", "files": "files", "type": "t"}


def children(scan_id: int, dir_id: int, sort="size", order="desc", offset=0, limit=200, q="") -> dict:
    con = store.scan_db(scan_id)
    col = SORTS.get(sort, "size")
    order = "ASC" if order == "asc" else "DESC"
    where_d, where_f, args_d, args_f = "parent=?", "dir=?", [dir_id], [dir_id]
    if q:
        like = "%" + q.replace("%", "").replace("_", "\\_") + "%"
        where_d += " AND name LIKE ? ESCAPE '\\'"
        where_f += " AND name LIKE ? ESCAPE '\\'"
        args_d.append(like)
        args_f.append(like)
    sql = f"""SELECT * FROM (
        SELECT 0 AS t, id, name, '' AS ext, size, files, dirs, mtime, flags, 0 AS attrs, NULL AS cat, cats FROM dirs WHERE {where_d}
        UNION ALL
        SELECT 1 AS t, id, name, ext, size, 1, 0, mtime, 0, attrs, cat, NULL FROM files WHERE {where_f})
        ORDER BY {col} {order}, name COLLATE NOCASE LIMIT ? OFFSET ?"""
    rows = con.execute(sql, (*args_d, *args_f, int(limit), int(offset))).fetchall()
    total = con.execute(f"SELECT (SELECT COUNT(*) FROM dirs WHERE {where_d}) + (SELECT COUNT(*) FROM files WHERE {where_f})",
                        (*args_d, *args_f)).fetchone()[0]
    items = []
    for r in rows:
        if r["t"] == 0:
            items.append({"type": "dir", "id": r["id"], "name": r["name"], "size": r["size"], "files": r["files"],
                          "dirs": r["dirs"], "mtime": r["mtime"], "flags": r["flags"],
                          "cats": json.loads(r["cats"]) if r["cats"] else None})
        else:
            items.append({"type": "file", "id": r["id"], "name": r["name"], "ext": r["ext"], "size": r["size"],
                          "mtime": r["mtime"], "attrs": r["attrs"], "cat": r["cat"]})
    return {"items": items, "total": total, "offset": offset}


def subdirs(scan_id: int, dir_id: int, limit=500) -> list[dict]:
    con = store.scan_db(scan_id)
    rows = con.execute("SELECT id, name, size, files, dirs, flags, last FROM dirs WHERE parent=? ORDER BY size DESC LIMIT ?",
                       (dir_id, limit)).fetchall()
    return [{"id": r["id"], "name": r["name"], "size": r["size"], "files": r["files"], "dirs": r["dirs"],
             "flags": r["flags"], "has_children": r["last"] > r["id"]} for r in rows]


def treemap(scan_id: int, dir_id=None, depth=3, max_children=60, min_frac=0.0015) -> dict:
    """Nested children for the treemap. Small items are folded into one 'n smaller items' block."""
    con = store.scan_db(scan_id)
    root = get_dir(con, dir_id)
    if root is None:
        raise KeyError("Folder not found")
    total = max(1, root["size"])
    budget = [6000]
    chain = [0]

    def node_for_dir(r, level):
        n = {"id": r["id"], "t": "d", "name": r["name"], "size": r["size"], "flags": r["flags"],
             "cats": json.loads(r["cats"]) if r["cats"] else None, "files": r["files"]}
        if level < depth and r["size"] > 0 and budget[0] > 0 and (r["last"] > r["id"] or r["own_files"]):
            n["children"] = kids(r, level + 1)
        return n

    def kids(r, level):
        out = []
        threshold = total * min_frac
        lim = max_children if level == 1 else max(8, max_children // (2 * level))
        drows = con.execute("SELECT * FROM dirs WHERE parent=? AND size>0 ORDER BY size DESC LIMIT ?", (r["id"], lim)).fetchall()
        frows = con.execute("SELECT id, name, ext, size, cat, mtime FROM files WHERE dir=? AND size>0 ORDER BY size DESC LIMIT ?",
                            (r["id"], lim)).fetchall()
        items = [("d", x) for x in drows] + [("f", x) for x in frows]
        items.sort(key=lambda it: -it[1]["size"])
        shown = 0
        rest_size = r["size"]
        rest_count = r["files"] + r["dirs"]
        for kind, x in items[:lim]:
            if x["size"] < threshold and shown >= 3:
                break
            budget[0] -= 1
            if kind == "d":
                # a folder that is nearly all of its parent (Program Files (x86) > Steam > steamapps)
                # does not use up a depth level, so the interesting contents still show
                free = x["size"] >= 0.85 * r["size"] and level > 1 and chain[0] < 6
                if free:
                    chain[0] += 1
                out.append(node_for_dir(x, level - 1 if free else level))
                rest_count -= x["files"] + x["dirs"] + 1
            else:
                out.append({"id": x["id"], "t": "f", "name": x["name"], "size": x["size"], "cat": x["cat"], "ext": x["ext"]})
                rest_count -= 1
            rest_size -= x["size"]
            shown += 1
        if rest_size > 0:
            out.append({"t": "rest", "name": f"{max(rest_count, 1):,} smaller items", "size": rest_size, "count": rest_count})
        return out

    tree = node_for_dir(root, 0)
    tree["crumbs"] = breadcrumbs(con, root)
    return tree


def cat_stats(scan_id: int, dir_id=None) -> list[dict]:
    con = store.scan_db(scan_id)
    root = root_dir(con)
    r = get_dir(con, dir_id) if dir_id else root
    out = []
    if r["id"] == root["id"]:
        rows = {x["cat"]: x for x in con.execute("SELECT * FROM cat_stats")}
        for cat in range(C.NCAT):
            x = rows.get(cat)
            item = {"cat": cat, "name": C.CATEGORIES[cat], "color": C.COLORS[cat], "desc": C.DESCRIPTIONS[cat],
                    "size": 0, "files": 0, "folders": 0}
            if x:
                item.update(size=x["size"], files=x["files"], folders=x["folders"])
                if x["largest_file"]:
                    f = con.execute("SELECT f.*, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir WHERE f.id=?",
                                    (x["largest_file"],)).fetchone()
                    if f:
                        item["largest_file"] = file_dict(f)
                if x["largest_dir"]:
                    d = con.execute("SELECT id, path, size FROM dirs WHERE id=?", (x["largest_dir"],)).fetchone()
                    if d:
                        item["largest_dir"] = {"id": d["id"], "path": d["path"], "cat_size": x["largest_dir_size"]}
            item["avg"] = item["size"] / item["files"] if item["files"] else 0
            out.append(item)
        return out
    # a sub-folder: aggregate over its id range
    rows = con.execute("SELECT cat, SUM(size) s, COUNT(*) n, COUNT(DISTINCT dir) dd, MAX(size) mx FROM files "
                       "WHERE dir BETWEEN ? AND ? GROUP BY cat", (r["id"], r["last"])).fetchall()
    by = {x["cat"]: x for x in rows}
    for cat in range(C.NCAT):
        x = by.get(cat)
        out.append({"cat": cat, "name": C.CATEGORIES[cat], "color": C.COLORS[cat], "desc": C.DESCRIPTIONS[cat],
                    "size": x["s"] if x else 0, "files": x["n"] if x else 0, "folders": x["dd"] if x else 0,
                    "avg": (x["s"] / x["n"]) if x and x["n"] else 0})
    return out


def ext_stats(scan_id: int, dir_id=None, sort="size", limit=2000) -> list[dict]:
    con = store.scan_db(scan_id)
    root = root_dir(con)
    order = {"size": "size DESC", "files": "files DESC", "avg": "CAST(size AS REAL)/files DESC", "name": "ext ASC"}.get(sort, "size DESC")
    if not dir_id or int(dir_id) == root["id"]:
        rows = con.execute(f"SELECT ext, size, files, largest, cat FROM ext_stats ORDER BY {order} LIMIT ?", (limit,)).fetchall()
    else:
        r = get_dir(con, dir_id)
        rows = con.execute(f"""SELECT ext, SUM(size) size, COUNT(*) files, MAX(size) largest, MAX(cat) cat FROM files
                               WHERE dir BETWEEN ? AND ? GROUP BY ext ORDER BY {order} LIMIT ?""", (r["id"], r["last"], limit)).fetchall()
    return [{"ext": x["ext"], "size": x["size"], "files": x["files"], "largest": x["largest"],
             "avg": x["size"] / x["files"] if x["files"] else 0, "cat": x["cat"]} for x in rows]


def histogram(scan_id: int, kind: str, dir_id=None) -> list[dict]:
    con = store.scan_db(scan_id)
    root = root_dir(con)
    labels = {"size": SIZE_LABELS, "age": AGE_LABELS}.get(kind)
    if not dir_id or int(dir_id) == root["id"]:
        rows = con.execute("SELECT bucket, size, files FROM hist WHERE kind=? ORDER BY bucket", (kind,)).fetchall()
    else:
        r = get_dir(con, dir_id)
        expr = {"size": SIZE_BUCKET_SQL, "age": AGE_BUCKET_SQL,
                "year": "CAST(strftime('%Y', mtime, 'unixepoch') AS INTEGER)"}[kind]
        rows = con.execute(f"SELECT {expr} AS bucket, SUM(size) size, COUNT(*) files FROM files WHERE dir BETWEEN ? AND ? "
                           f"GROUP BY bucket ORDER BY bucket", (r["id"], r["last"])).fetchall()
    out = []
    have = {x["bucket"]: x for x in rows}
    if labels:
        for i, lab in enumerate(labels):
            x = have.get(i)
            out.append({"bucket": i, "label": lab, "size": x["size"] if x else 0, "files": x["files"] if x else 0})
    else:
        for x in rows:
            if x["bucket"] is not None and x["bucket"] > 1979:
                out.append({"bucket": x["bucket"], "label": str(x["bucket"]), "size": x["size"], "files": x["files"]})
    return out


def heavy_dirs(scan_id: int, dir_id=None, limit=50, mode="own") -> list[dict]:
    """mode='own': folders that directly hold the most bytes (where big files actually live).
    mode='children': largest direct sub-folders."""
    con = store.scan_db(scan_id)
    r = get_dir(con, dir_id)
    if mode == "children":
        rows = con.execute("SELECT * FROM dirs WHERE parent=? ORDER BY size DESC LIMIT ?", (r["id"], limit)).fetchall()
    else:
        rows = con.execute("SELECT * FROM dirs WHERE id BETWEEN ? AND ? ORDER BY own_size DESC LIMIT ?",
                           (r["id"], r["last"], limit)).fetchall()
    return [dir_dict(x) for x in rows]


def largest_dirs_at_depth(scan_id: int, depth_below=2, limit=30, dir_id=None) -> list[dict]:
    con = store.scan_db(scan_id)
    r = get_dir(con, dir_id)
    rows = con.execute("SELECT * FROM dirs WHERE id BETWEEN ? AND ? AND depth BETWEEN ? AND ? ORDER BY size DESC LIMIT ?",
                       (r["id"], r["last"], r["depth"] + 1, r["depth"] + depth_below, limit)).fetchall()
    return [dir_dict(x) for x in rows]


# ---------------------------------------------------------------- search & filters

def _like_pattern(text: str) -> str:
    t = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    if "*" in text or "?" in text:
        return t.replace("*", "%").replace("?", "_")
    return "%" + t + "%"


def build_filter(con, f: dict) -> tuple[str, list]:
    where, args = [], []
    words = str(f.get("name") or "").split()
    pure_ext = [w for w in words if re.fullmatch(r"\*\.[\w-]+", w)]
    if pure_ext:  # "*.iso" is just an extension filter, which has an index
        words = [w for w in words if w not in pure_ext]
        f = dict(f, ext=",".join([e[1:] for e in pure_ext] + ([f["ext"]] if f.get("ext") else [])))
    if words:
        for word in words:
            where.append("f.name LIKE ? ESCAPE '\\'")
            args.append(_like_pattern(word))
    exts = [e.strip().lower() for e in str(f.get("ext") or "").replace(";", ",").split(",") if e.strip()]
    if exts:
        exts = [e if e.startswith(".") or e == "(none)" else "." + e for e in exts]
        exts = ["" if e == "(none)" else e for e in exts]
        where.append(f"f.ext IN ({','.join('?' * len(exts))})")
        args += exts
    cats = f.get("cat")
    if cats not in (None, "", []):
        if not isinstance(cats, list):
            cats = [cats]
        cats = [int(c) for c in cats]
        where.append(f"f.cat IN ({','.join('?' * len(cats))})")
        args += cats
    if f.get("min_size") not in (None, ""):
        where.append("f.size >= ?")
        args.append(int(float(f["min_size"])))
    if f.get("max_size") not in (None, ""):
        where.append("f.size <= ?")
        args.append(int(float(f["max_size"])))
    if f.get("mod_after"):
        where.append("f.mtime >= ?")
        args.append(float(f["mod_after"]))
    if f.get("mod_before"):
        where.append("f.mtime < ?")
        args.append(float(f["mod_before"]))
    if f.get("acc_before"):
        where.append("f.atime < ?")
        args.append(float(f["acc_before"]))
    if f.get("hidden"):
        where.append(f"f.attrs & {FA_HIDDEN}")
    if f.get("system"):
        where.append(f"f.attrs & {FA_SYSTEM}")
    if f.get("no_system"):
        where.append(f"NOT (f.attrs & {FA_SYSTEM}) AND f.cat != {C.SYSTEM}")
    dir_id = f.get("dir_id")
    if not dir_id and f.get("dir_path"):
        d = get_dir(con, path=f["dir_path"])
        if d is None:
            where.append("0")
        else:
            dir_id = d["id"]
    if dir_id:
        d = con.execute("SELECT id, last FROM dirs WHERE id=?", (int(dir_id),)).fetchone()
        if d:
            where.append("f.dir BETWEEN ? AND ?")
            args += [d["id"], d["last"]]
    if f.get("hash"):
        where.append("f.hash = ?")
        args.append(f["hash"])
    return (" AND ".join(where) or "1"), args


FILE_SORTS = {"size": "f.size", "name": "f.name COLLATE NOCASE", "mtime": "f.mtime", "ext": "f.ext", "path": "d.path COLLATE NOCASE",
              "atime": "f.atime", "ctime": "f.ctime", "cat": "f.cat"}


def search(scan_id: int, f: dict, sort="size", order="desc", offset=0, limit=200, count=True) -> dict:
    con = store.scan_db(scan_id)
    where, args = build_filter(con, f)
    col = FILE_SORTS.get(sort, "f.size")
    direction = "ASC" if order == "asc" else "DESC"
    t0 = time.time()
    rows = con.execute(f"SELECT f.*, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir WHERE {where} "
                       f"ORDER BY {col} {direction}, f.id LIMIT ? OFFSET ?", (*args, int(limit), int(offset))).fetchall()
    out = {"items": [file_dict(r) for r in rows], "offset": offset}
    if count:
        cnt = con.execute(f"SELECT COUNT(*), COALESCE(SUM(f.size),0) FROM files f WHERE {where}", args).fetchone()
        out["total"], out["total_size"] = cnt[0], cnt[1]
    out["ms"] = round((time.time() - t0) * 1000)
    return out


def search_dirs(scan_id: int, name: str, limit=100) -> list[dict]:
    con = store.scan_db(scan_id)
    rows = con.execute("SELECT * FROM dirs WHERE name LIKE ? ESCAPE '\\' ORDER BY size DESC LIMIT ?",
                       (_like_pattern(name), limit)).fetchall()
    return [dir_dict(r) for r in rows]


def file_detail(scan_id: int, file_id: int) -> dict:
    con = store.scan_db(scan_id)
    r = con.execute("SELECT f.*, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir WHERE f.id=?", (file_id,)).fetchone()
    if r is None:
        raise KeyError("File not in this scan")
    d = file_dict(r)
    d["cat_name"] = C.CATEGORIES[d["cat"]]
    d["attr_names"] = attr_names(d["attrs"])
    d["hidden"] = bool(d["attrs"] & FA_HIDDEN)
    d["system"] = bool(d["attrs"] & FA_SYSTEM)
    d["type_name"] = type_name(d["ext"], d["cat"])
    # live values: the file may have changed since the scan
    try:
        st = os.stat(long(d["path"]), follow_symlinks=False)
        d["live"] = {"exists": True, "size": st.st_size, "mtime": st.st_mtime, "atime": st.st_atime,
                     "ctime": getattr(st, "st_birthtime", st.st_ctime), "attrs": st.st_file_attributes,
                     "attr_names": attr_names(st.st_file_attributes)}
    except OSError as e:
        d["live"] = {"exists": False, "error": e.strerror}
    if d.get("hash"):
        d["copies"] = con.execute("SELECT COUNT(*) FROM files WHERE hash=?", (d["hash"],)).fetchone()[0]
    return d


TYPE_NAMES = {".exe": "Application", ".dll": "Application extension", ".msi": "Windows Installer package",
              ".zip": "Compressed (zipped) folder", ".7z": "7-Zip archive", ".rar": "RAR archive", ".iso": "Disc image",
              ".pdf": "PDF document", ".docx": "Word document", ".xlsx": "Excel workbook", ".pptx": "PowerPoint presentation",
              ".mp4": "MP4 video", ".mkv": "Matroska video", ".mov": "QuickTime video", ".mp3": "MP3 audio",
              ".wav": "WAV audio", ".flac": "FLAC audio", ".jpg": "JPEG image", ".jpeg": "JPEG image", ".png": "PNG image",
              ".psd": "Photoshop document", ".blend": "Blender project", ".txt": "Text document", ".sys": "System file",
              ".tmp": "Temporary file", ".log": "Log file", ".json": "JSON file", ".db": "Database file",
              ".vhdx": "Virtual hard disk", ".bak": "Backup file", ".pak": "Game data package", ".py": "Python source"}


def type_name(ext: str, cat: int) -> str:
    if ext in TYPE_NAMES:
        return TYPE_NAMES[ext]
    if not ext:
        return "File"
    return f"{ext[1:].upper()} file ({C.CATEGORIES[cat]})"


def overview() -> dict:
    """Combine the latest snapshot of each drive into one system view."""
    from .winapi import logical_drives
    drives = logical_drives()
    latest = store.latest_scans_by_root()
    total = sum(d["total"] for d in drives if d["ready"] and d["drive_type"] != "network")
    free = sum(d["free"] for d in drives if d["ready"] and d["drive_type"] != "network")
    cats = [0] * C.NCAT
    files = dirs = 0
    scans_used = []
    for d in drives:
        s = latest.get(d["root"].rstrip("\\").lower())
        if s:
            scans_used.append(s)
            files += s["files"] or 0
            dirs += s["dirs"] or 0
            for i, v in enumerate(s.get("cats") or []):
                cats[i] += v
    top_files, top_dirs = [], []
    for s in scans_used:
        try:
            con = store.scan_db(s["id"])
        except FileNotFoundError:
            continue
        for r in con.execute("SELECT f.*, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir ORDER BY f.size DESC LIMIT 12"):
            fd = file_dict(r)
            fd["scan_id"] = s["id"]
            top_files.append(fd)
        root = root_dir(con)
        for r in con.execute("SELECT * FROM dirs WHERE depth BETWEEN ? AND ? ORDER BY size DESC LIMIT 60",
                             (root["depth"] + 1, root["depth"] + 7)):
            dd = dir_dict(r)
            dd["scan_id"] = s["id"]
            top_dirs.append(dd)
    top_files.sort(key=lambda x: -x["size"])
    top_dirs.sort(key=lambda x: -x["size"])
    # drop folders that are just the parent of a bigger listed folder with nearly the same size
    pruned = []
    for d in top_dirs:
        pre = d["path"].lower().rstrip("\\") + "\\"
        # an ancestor is redundant when one listed sub-folder already explains most of it
        if any(o is not d and o["path"].lower().startswith(pre) and o["size"] >= 0.8 * d["size"] for o in top_dirs):
            continue
        pruned.append(d)
    return {
        "total": total, "free": free, "used": total - free, "drives": len([d for d in drives if d["ready"]]),
        "files": files, "dirs": dirs, "cats": [{"cat": i, "name": C.CATEGORIES[i], "color": C.COLORS[i], "size": v}
                                               for i, v in enumerate(cats)],
        "scans": scans_used, "top_files": top_files[:12], "top_dirs": pruned[:12],
        "recent": store.list_scans()[:8], "scanned_drives": len(scans_used),
    }
