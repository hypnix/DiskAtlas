"""Cleanup Manager: finds space-recovery candidates and deletes only what the user confirmed.

Safety model
  safe     - explicitly temporary (old temp folder contents, Recycle Bin)
  review   - probably unneeded, but only the user can tell (large files, old downloads, old archives)
  caution  - application data or protected locations; deleting may break an app
  protected- never deleted by this app (Windows, system files, drive roots, volume metadata)
Age alone never makes a file a candidate: "unused downloads" requires the Downloads folder AND no
access for a long time, "old archives" requires archive type AND location AND age.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import time

from . import categories as C
from . import paths, store
from .analytics import join_path
from .winapi import (ALLOC_MASK, FA_HIDDEN, FA_READONLY, FA_SYSTEM, known_folders, on_disk_size, recycle_bin_info,
                     send_to_recycle_bin)

DAY = 86400
LIMIT = 400

CACHE_NAMES = ("cache", "code cache", "gpucache", "shadercache", "dxcache", "d3dscache", "cachestorage", "service worker",
               "inetcache", "npm-cache", "glcache", "crashpad", "crashdumps")


_norm = paths.norm
_USER_DATA = ("home", "users", "public", "appdata", "localappdata", "locallow", "documents", "desktop", "downloads",
              "pictures", "music", "videos", "onedrive", "program_files", "program_files_x86", "program_data", "temp", "windir")
_roots_cache: dict = {"key": None, "data": None}


def _roots() -> dict:
    """The folders the rules are about, in every spelling, plus all their parents and their identity on disk."""
    kf = known_folders()
    key = tuple(sorted((k, v) for k, v in kf.items() if v))
    if _roots_cache["key"] == key:
        return _roots_cache["data"]
    forms = {k: {_norm(kf[k]), paths.canon(kf[k])} for k in _USER_DATA if kf.get(k)}
    home = kf["home"]
    exact = {_norm(os.path.join(home, n)) for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos",
                                                    "AppData", "OneDrive")}
    exact |= {_norm(v) for v in (os.environ.get("OneDrive"), os.environ.get("OneDriveCommercial"), store.DATA_DIR) if v}
    for f in forms.values():
        exact |= f
    parents = set()
    for p in exact:
        while len(os.path.dirname(p)) > 3 and os.path.dirname(p) != p:
            p = os.path.dirname(p)
            parents.add(p)
    ids = {i for i in (paths.identity(p) for p in exact | parents) if i}
    inside = {k: {i for i in (paths.identity(p) for p in forms.get(k, ())) if i}
              for k in ("windir", "program_files", "program_files_x86", "program_data", "appdata", "localappdata", "locallow")}
    data = {"forms": forms, "exact": exact, "parents": parents, "ids": ids, "inside": inside}
    _roots_cache.update(key=key, data=data)
    return data


def _inside(p: str, forms) -> bool:
    return any(p.startswith(f + "\\") for f in forms)


def _classify(p: str, roots: dict) -> tuple[str, str]:
    """Rules for one normalised spelling of a path."""
    forms = roots["forms"]
    drive, rest = os.path.splitdrive(p)
    if not rest.strip("\\"):
        return "protected", "Drive root"
    if p in forms["windir"] or _inside(p, forms["windir"]):
        return "protected", "Inside the Windows folder - use Windows Disk Cleanup / Storage Sense instead"
    top = rest.strip("\\").split("\\")
    if top[0] == "$recycle.bin":
        return "protected", "Recycle Bin internals - use 'Empty Recycle Bin' instead"
    if top[0] in ("system volume information", "recovery", "$winreagent", "boot", "efi"):
        return "protected", "Windows volume / recovery data"
    if len(top) == 1 and top[0] in C.SYSTEM_ROOT_FILES:
        return "protected", "Windows page/hibernation/swap file"
    if p in roots["exact"]:
        return "protected", "Top-level system or profile folder"
    if p in roots["parents"]:
        return "protected", "Contains your profile or other important folders"
    user = next((p[len(u) + 1:].split("\\") for u in forms.get("users", ()) if p.startswith(u + "\\")), [])
    if len(user) == 1:
        return "protected", "A user's profile folder"
    if len(user) in (2, 3) and user[1] == "appdata" and (len(user) == 2 or user[2] in ("local", "locallow", "roaming")):
        return "protected", "Holds the settings and data of all programs"
    for key, why in (("program_files", "installed program"), ("program_files_x86", "installed program")):
        if _inside(p, forms.get(key, ())):
            return "caution", f"Part of an {why} - uninstall it from Windows Settings instead if you no longer need it"
    if _inside(p, forms.get("program_data", ())):
        return "caution", "Contains shared application data; apps may stop working"
    is_cache = any(seg in CACHE_NAMES for seg in p.split("\\"))
    if (len(user) > 3 and user[1] == "appdata") or any(_inside(p, forms.get(k, ())) for k in ("appdata", "localappdata", "locallow")):
        if _inside(p, forms["temp"]):
            return "ok", "Temporary folder"
        if is_cache:
            return "caution", "Application cache - usually rebuilt automatically; close the app first"
        return "caution", "Application data - settings, saves or logins may be lost"
    if len(user) > 1 and user[1].startswith("."):
        if user[1] in (".ssh", ".gnupg", ".aws", ".azure", ".kube"):
            return "caution", "Holds keys or logins - you may lose access to servers or accounts"
        if is_cache:
            return "caution", "Application cache - usually rebuilt automatically; close the app first"
        return "caution", "Settings folder of a program - settings or logins may be lost"
    return "ok", ""


_RANK = {"ok": 0, "caution": 1, "protected": 2}


def protection(path: str, attrs: int = 0, is_dir: bool = False, deep: bool = True) -> tuple[str, str]:
    """Return (level, reason) for a path. level in protected | caution | ok.

    deep=True also resolves the path on disk and compares file identities, so no alternative spelling gets
    past the rules. Deleting and reviewing always use it; suggestion lists use the cheap text check."""
    roots = _roots()
    found = [_classify(_norm(path), roots)]
    if deep:
        found.append(_classify(paths.canon(path), roots))
        if not paths.is_link(path):
            me = paths.identity(path)
            if me and me in roots["ids"]:
                found.append(("protected", "Top-level system or profile folder"))
        parent = paths.plain(path).rstrip("\\")
        while os.path.dirname(parent) != parent:
            parent = os.path.dirname(parent)
            pid = paths.identity(parent)
            if not pid:
                continue
            for key, ids in roots["inside"].items():
                if pid in ids:
                    temp = found[0][1] == "Temporary folder" or found[1][1] == "Temporary folder"
                    if key == "windir":
                        found.append(("protected", "Inside the Windows folder"))
                    elif not temp:
                        found.append(("caution", "Belongs to installed programs or their data"))
    level, reason = max(found, key=lambda f: _RANK[f[0]])
    if level != "protected" and attrs & FA_SYSTEM:
        return "protected", "Marked as a system file"
    if level == "ok" and attrs & FA_HIDDEN:
        return "caution", "Hidden file or folder"
    return level, reason


def _item(kind, path, size, reason, safety, scan_id, *, id=None, mtime=None, extra=None, files=None):
    level, why = protection(path, 0, kind == "dir", deep=False)
    if level == "protected":
        return None
    warn = None
    if level == "caution":
        warn = why
        safety = "review" if "cache" in why.lower() and safety in ("safe", "review") else "caution"
    d = {"kind": kind, "path": path, "name": os.path.basename(path.rstrip("\\")) or path, "size": size, "reason": reason,
         "safety": safety, "warn": warn, "scan_id": scan_id, "id": id, "mtime": mtime, "recoverable": size}
    if files is not None:
        d["files"] = files
    if extra:
        d.update(extra)
    return d


def _under(con, path):
    from .analytics import get_dir
    return get_dir(con, path=path)


def suggestions(scan_ids: list[int]) -> dict:
    s = store.get_settings()
    kf = known_folders()
    now = time.time()
    groups = {k: [] for k in ("large", "duplicates", "temp", "installers", "empty", "archives", "downloads", "backups",
                              "recycle", "cache")}
    seen_drives = set()
    for sid in scan_ids:
        scan = store.get_scan(sid)
        if not scan:
            continue
        con = store.scan_db(sid)
        J = "SELECT f.*, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir"
        # large files (excluding system)
        for r in con.execute(f"{J} WHERE f.size >= ? AND f.cat != ? AND NOT (f.attrs & ?) ORDER BY f.size DESC LIMIT ?",
                             (int(s["large_file_threshold"]), C.SYSTEM, FA_SYSTEM, LIMIT)):
            it = _item("file", join_path(r["dpath"], r["name"]), r["size"],
                       f"Large {C.CATEGORIES[r['cat']].lower()} file - review whether you still need it", "review", sid,
                       id=r["id"], mtime=r["mtime"], extra={"cat": r["cat"]})
            if it:
                groups["large"].append(it)
        # temp folders: list their direct contents
        temps = {_norm(kf["temp"]), _norm(os.path.join(kf["windir"], "Temp"))}
        for tp in temps:
            d = _under(con, tp)
            if not d:
                continue
            def temp_safety(mtime):
                # anything touched in the last day probably belongs to a program that is still running
                if (mtime or 0) > now - DAY:
                    return "review", "Temporary, but changed in the last 24 hours - a running program may still be using it"
                return "safe", "Temporary content not changed for over a day"
            for r in con.execute("SELECT * FROM dirs WHERE parent=? AND size>0 ORDER BY size DESC LIMIT ?", (d["id"], LIMIT)):
                level, why = temp_safety(r["mtime"])
                it = _item("dir", r["path"], r["size"], why + " (items in use are skipped)", level, sid,
                           id=r["id"], mtime=r["mtime"], files=r["files"])
                if it:
                    groups["temp"].append(it)
            for r in con.execute(f"{J} WHERE f.dir=? AND f.size>0 ORDER BY f.size DESC LIMIT ?", (d["id"], LIMIT)):
                level, why = temp_safety(r["mtime"])
                it = _item("file", join_path(r["dpath"], r["name"]), r["size"], why, level, sid, id=r["id"],
                           mtime=r["mtime"])
                if it:
                    groups["temp"].append(it)
        # scattered temp-type files elsewhere (.tmp, .dmp, partial downloads) older than a week
        for r in con.execute(f"{J} WHERE f.ext IN ('.tmp','.dmp','.mdmp','.crdownload','.part') AND f.mtime < ? AND f.size > 1048576 "
                             f"ORDER BY f.size DESC LIMIT ?", (now - 7 * DAY, LIMIT)):
            path = join_path(r["dpath"], r["name"])
            if any(path.lower().startswith(t.lower() + "\\") for t in temps):
                continue
            why = {".dmp": "Crash dump", ".mdmp": "Crash dump", ".crdownload": "Unfinished browser download",
                   ".part": "Unfinished download"}.get(r["ext"], "Temporary file")
            it = _item("file", path, r["size"], f"{why}, not modified for over a week", "review", sid, id=r["id"], mtime=r["mtime"])
            if it:
                groups["temp"].append(it)
        # caches
        cache_sql = " OR ".join(["lower(name)=?"] * len(CACHE_NAMES))
        for r in con.execute(f"SELECT * FROM dirs d WHERE ({cache_sql}) AND size > 5242880 AND NOT EXISTS (SELECT 1 FROM dirs p "
                             f"WHERE p.id=d.parent AND lower(p.name) IN ({','.join('?' * len(CACHE_NAMES))})) "
                             f"ORDER BY size DESC LIMIT ?", (*CACHE_NAMES, *CACHE_NAMES, LIMIT)):
            it = _item("dir", r["path"], r["size"], "Cache folder - the app rebuilds it as needed (close the app first)",
                       "review", sid, id=r["id"], mtime=r["mtime"], files=r["files"])
            if it:
                groups["cache"].append(it)
        # installers outside system installer caches, not touched for 30+ days
        for r in con.execute(f"{J} WHERE f.cat=? AND f.mtime < ? AND f.size > 1048576 ORDER BY f.size DESC LIMIT ?",
                             (C.INSTALLERS, now - 30 * DAY, LIMIT * 2)):
            path = join_path(r["dpath"], r["name"])
            low = path.lower()
            if "\\package cache\\" in low or "\\windows\\installer" in low or "\\program files" in low:
                continue
            it = _item("file", path, r["size"], "Installer not modified for over 30 days - check that you can get it again "
                       "before removing it", "review", sid, id=r["id"], mtime=r["mtime"])
            if it:
                groups["installers"].append(it)
            if len(groups["installers"]) >= LIMIT:
                break
        # empty folders (top-most only, user areas only)
        for r in con.execute("""SELECT d.* FROM dirs d JOIN dirs p ON p.id=d.parent WHERE d.files=0
                                AND d.flags & 7 = 0 AND p.files > 0 AND d.depth > 2
                                AND NOT EXISTS (SELECT 1 FROM dirs l WHERE l.id BETWEEN d.id AND d.last AND l.flags & 7)
                                ORDER BY d.mtime LIMIT ?""",
                             (LIMIT * 3,)):
            it = _item("dir", r["path"], 0, "Empty folder (contains no files)", "review", sid, id=r["id"], mtime=r["mtime"], files=0)
            if it and it["safety"] != "caution":
                groups["empty"].append(it)
            if len(groups["empty"]) >= LIMIT:
                break
        # old archives in user areas
        user_roots = [kf["downloads"], kf["desktop"], kf["documents"]]
        for root in user_roots:
            d = _under(con, root)
            if not d:
                continue
            for r in con.execute(f"{J} WHERE f.cat=? AND f.dir BETWEEN ? AND ? AND f.mtime < ? AND f.size > 1048576 "
                                 f"ORDER BY f.size DESC LIMIT ?", (C.ARCHIVES, d["id"], d["last"], now - 365 * DAY, LIMIT)):
                path = join_path(r["dpath"], r["name"])
                stem = r["name"][: -len(r["ext"])] if r["ext"] else r["name"]
                extracted = con.execute("SELECT 1 FROM dirs WHERE parent=? AND lower(name)=lower(?)", (r["dir"], stem)).fetchone()
                reason = "Archive not modified in over a year"
                if extracted:
                    reason += f"; an extracted folder '{stem}' sits next to it, so the archive may be redundant"
                it = _item("file", path, r["size"], reason, "review", sid, id=r["id"], mtime=r["mtime"],
                           extra={"extracted": bool(extracted)})
                if it:
                    groups["archives"].append(it)
        # unused downloads: in Downloads, not modified AND not opened for N days
        d = _under(con, kf["downloads"])
        if d:
            cutoff = now - int(s["unused_days"]) * DAY
            for r in con.execute(f"{J} WHERE f.dir BETWEEN ? AND ? AND f.mtime < ? AND f.atime < ? AND f.size > 1048576 "
                                 f"ORDER BY f.size DESC LIMIT ?", (d["id"], d["last"], cutoff, cutoff, LIMIT)):
                it = _item("file", join_path(r["dpath"], r["name"]), r["size"],
                           f"In Downloads and not opened or changed for {s['unused_days']}+ days", "review", sid,
                           id=r["id"], mtime=r["mtime"], extra={"atime": r["atime"]})
                if it:
                    groups["downloads"].append(it)
        # backups
        for r in con.execute(f"{J} WHERE f.ext IN ('.bak','.bkp','.old','.backup','.blend1') AND f.size > 1048576 "
                             f"ORDER BY f.size DESC LIMIT ?", (LIMIT,)):
            it = _item("file", join_path(r["dpath"], r["name"]), r["size"], "Backup copy of another file - check the original "
                       "exists before removing", "review", sid, id=r["id"], mtime=r["mtime"])
            if it:
                groups["backups"].append(it)
        for r in con.execute("SELECT * FROM dirs WHERE lower(name) IN ('windows.old','backup','backups') AND size > 10485760 "
                             "ORDER BY size DESC LIMIT 50"):
            reason = ("Previous Windows installation - remove it with Settings > System > Storage > Temporary files"
                      if r["name"].lower() == "windows.old" else "Folder named backup - confirm another copy exists first")
            it = _item("dir", r["path"], r["size"], reason, "caution", sid, id=r["id"], mtime=r["mtime"], files=r["files"])
            if it:
                groups["backups"].append(it)
        # duplicates (from the hashing pass, if run)
        for g in con.execute("SELECT * FROM dup_groups ORDER BY wasted DESC LIMIT ?", (LIMIT,)):
            first = con.execute(f"{J} WHERE f.hash=? ORDER BY f.mtime LIMIT 1", (g["hash"],)).fetchone()
            if first:
                groups["duplicates"].append({"kind": "dupgroup", "path": join_path(first["dpath"], first["name"]),
                                             "name": first["name"], "size": g["size"] * g["count"], "recoverable": g["wasted"],
                                             "reason": f"{g['count']} identical copies (same content hash) - keep one",
                                             "safety": "review", "scan_id": sid, "gid": g["gid"], "count": g["count"], "hash": g["hash"]})
        drive = (scan["root"][:3]).upper()
        if drive not in seen_drives and len(drive) == 3 and drive[1] == ":":
            seen_drives.add(drive)
    for drv in sorted(seen_drives):
        rb = recycle_bin_info(drv)
        if rb["ok"] and rb["items"]:
            groups["recycle"].append({"kind": "recycle", "path": drv, "name": f"Recycle Bin on {drv}", "size": rb["size"],
                                      "recoverable": rb["size"], "reason": f"{rb['items']:,} deleted items still using space",
                                      "safety": "safe", "count": rb["items"]})
    meta = {
        "large": ("Large files", "Files above the large-file threshold. Size alone does not mean unneeded."),
        "duplicates": ("Duplicate files", "Identical content found more than once. Run duplicate detection to fill this in."),
        "temp": ("Temporary files", "Temp folders and stale temporary files. Items in use are skipped."),
        "installers": ("Old installers", "Setup files you have likely already installed."),
        "empty": ("Empty folders", "Folders without any files. They use almost no space but add clutter."),
        "archives": ("Old archives", "Archives in your user folders untouched for over a year."),
        "downloads": ("Unused downloads", "Downloads you have neither opened nor changed for a long time."),
        "backups": ("Old backups", "Backup copies and backup folders. Make sure another copy exists."),
        "recycle": ("Recycle Bin", "Deleted files still occupying disk space."),
        "cache": ("Cache directories", "App caches. Apps rebuild them, possibly running slower at first."),
    }
    out = []
    for key, items in groups.items():
        # de-duplicate paths that appear in several rules for the same group
        uniq, seen = [], set()
        for it in items:
            k = it["path"].lower()
            if k not in seen:
                seen.add(k)
                uniq.append(it)
        title, desc = meta[key]
        out.append({"key": key, "title": title, "desc": desc, "items": uniq,
                    "total": sum(i["recoverable"] for i in uniq), "count": len(uniq),
                    "safe": sum(i["recoverable"] for i in uniq if i["safety"] == "safe")})
    order = ["temp", "recycle", "cache", "duplicates", "installers", "downloads", "large", "archives", "backups", "empty"]
    out.sort(key=lambda g: order.index(g["key"]))
    rows = [it for g in out if g["key"] not in ("large", "duplicates") for it in g["items"]]
    safe = _union([it for it in rows if it["safety"] == "safe"])
    total = _union(rows)
    # duplicate copies only add what the other groups do not already cover
    covered = {it["path"].lower().rstrip("\\") for it in rows}
    for it in groups["duplicates"]:
        con = store.scan_db(it["scan_id"])
        copies = con.execute("SELECT d.path AS dpath, f.name FROM files f JOIN dirs d ON d.id=f.dir WHERE f.hash=?", (it.pop("hash"),))
        left = sum(1 for r in copies if not _covered(join_path(r["dpath"], r["name"]).lower(), covered))
        total += min(it["recoverable"], left * (it["size"] // it["count"]))
    return {"groups": out, "total": total, "safe": safe}


def _covered(path: str, folders: set[str]) -> bool:
    while True:
        if path in folders:
            return True
        up = os.path.dirname(path)
        if up == path:
            return False
        path = up


def _union(items: list[dict]) -> int:
    """Total recoverable bytes, counting an item once even if several rules or a listed parent folder include it."""
    folders = {it["path"].lower().rstrip("\\") for it in items if it["kind"] != "recycle"}
    seen, total = set(), 0
    for it in items:
        key = it["path"].lower().rstrip("\\")
        if it["kind"] == "recycle":
            total += it["recoverable"]
        elif key not in seen and not _covered(os.path.dirname(key), folders):
            seen.add(key)
            total += it["recoverable"]
    return total


# ---------------------------------------------------------------- deletion

def _stat(path: str):
    return os.lstat(paths.long(path))


def _file_space(path: str, st) -> int:
    """Bytes a single file really occupies (sparse and compressed files occupy less than their size)."""
    if st.st_file_attributes & ALLOC_MASK:
        alloc = on_disk_size(paths.long(path))
        if alloc is not None:
            return alloc
    return st.st_size


def _measure(path: str, st) -> dict:
    """freed: bytes that come back when this is gone; logical: total file sizes; longest: longest path inside.
    A file with several names (hard links) only frees space when all its names are inside."""
    if not stat.S_ISDIR(st.st_mode):
        return {"freed": _file_space(path, st) if st.st_nlink <= 1 else 0, "logical": st.st_size, "longest": len(path)}
    freed, logical, longest = 0, 0, len(path)
    shared: dict = {}
    base = paths.long(path)
    extra = len(base) - len(path)
    for root, dirs, files in os.walk(base):
        for name in dirs:
            longest = max(longest, len(root) - extra + 1 + len(name))
        for name in files:
            full = os.path.join(root, name)
            longest = max(longest, len(full) - extra)
            try:
                fst = os.lstat(full)
            except OSError:
                continue
            logical += fst.st_size
            if fst.st_nlink > 1:
                seen = shared.setdefault((fst.st_dev, fst.st_ino), [0, fst.st_nlink, full, fst])
                seen[0] += 1
            else:
                freed += _file_space(full, fst)
    freed += sum(_file_space(full, fst) for n, links, full, fst in shared.values() if n >= links)
    return {"freed": freed, "logical": logical, "longest": longest}


def review(items: list[str]) -> list[dict]:
    """Classify a deletion request before anything happens."""
    out = []
    for p in items:
        bad = paths.problem(p)
        if bad:
            out.append({"path": p, "exists": True, "is_dir": False, "level": "protected", "reason": bad})
            continue
        row = {"path": p, "exists": True, "is_dir": False}
        attrs = 0
        try:
            st = _stat(p)
            attrs, row["is_dir"] = st.st_file_attributes, paths.is_real_dir(st)
            if stat.S_ISREG(st.st_mode):
                row["size"] = _file_space(p, st)  # the size now, not at scan time
        except OSError:
            row["exists"] = not paths.gone(p)
        row["level"], row["reason"] = protection(p, attrs, row["is_dir"])
        out.append(row)
    return out


def _remove_tree(path: str) -> int:
    """Delete a folder for good without following links. Returns how many entries could not be deleted."""
    failed = []

    def retry(func, name, exc):
        # Windows refuses to delete read-only files; the user already confirmed, so clear the flag and retry
        try:
            st = os.lstat(name)
            if st.st_file_attributes & FA_READONLY and not (st.st_file_attributes & 0x400):
                os.chmod(name, stat.S_IWRITE)
                func(name)
                return
        except OSError:
            pass
        failed.append(name)

    shutil.rmtree(paths.long(path), onexc=retry)
    return len(failed)


def _delete_forever(path: str, st) -> tuple[bool, str]:
    target = paths.long(path)
    try:
        if paths.is_real_dir(st):
            failed = _remove_tree(path)
            if not paths.gone(path):
                return False, f"Partly deleted; {failed} item(s) in use or protected. Rescan the folder to update its size"
        elif stat.S_ISDIR(st.st_mode) or st.st_file_attributes & 0x10:
            os.rmdir(target)  # a junction or folder link: removes the link, never what it points to
        else:
            if st.st_file_attributes & FA_READONLY and st.st_nlink <= 1:
                os.chmod(target, stat.S_IWRITE)
            os.remove(target)
    except OSError as e:
        return False, e.strerror or str(e)
    return True, "Deleted permanently"


def _duplicate_problem(path: str, st, keep: str, scan_id, deleting: set[str]) -> str | None:
    """Before deleting an extra copy: the copy to keep must still exist, be a different name, stay, and both must be
    exactly as they were when their contents were compared."""
    from .duplicates import partial_hash
    if paths.problem(keep):
        return "The copy to keep is not a valid path"
    k = paths.canon(keep)
    if k == paths.canon(path) or any(k == d or k.startswith(d + "\\") for d in deleting):
        return "The copy to keep is also being deleted"
    try:
        kst = _stat(keep)
    except OSError:
        return "The copy to keep is no longer there"
    con = store.scan_db(int(scan_id))
    rows = []
    for p in (path, keep):
        folder, name = os.path.split(p)
        rows.append(con.execute("SELECT f.hash, f.mtime, f.size, f.lsize FROM files f JOIN dirs d ON d.id=f.dir WHERE d.path=? AND f.name=?",
                                (folder if len(folder) > 3 else folder[:2] + "\\", name)).fetchone())
    if not all(rows) or not rows[0]["hash"] or rows[0]["hash"] != rows[1]["hash"]:
        return "These files are not known to be identical; run duplicate detection again"
    for r, s in zip(rows, (st, kst)):
        size = r["lsize"] if r["lsize"] is not None else r["size"]
        if s.st_size != size or s.st_mtime != r["mtime"]:
            return "One of the copies changed since the check; rescan and run duplicate detection again"
    try:
        if partial_hash(path, st.st_size) != partial_hash(keep, kst.st_size):
            return "The copies are no longer identical"
    except OSError as e:
        return f"Could not compare the copies: {e.strerror or e}"
    return None


def delete_items(items: list[dict], mode: str, acknowledged: bool) -> dict:
    """items: [{path, scan_id?, keep?}]; mode recycle|permanent. Protected paths are always refused; caution paths
    require acknowledged=True. `keep` is the copy that stays when deleting a duplicate."""
    results = []
    freed = 0
    touched: dict[int, list] = {}
    deleting = {paths.canon(it["path"]) for it in items if not paths.problem(it.get("path"))}

    def refuse(p, msg):
        results.append({"path": p if isinstance(p, str) else "?", "ok": False, "msg": msg})

    for it in items:
        p = it.get("path")
        bad = paths.problem(p)
        if bad:
            refuse(p, "Refused: " + bad)
            continue
        try:
            st = _stat(p)
        except OSError as e:
            if paths.gone(p):
                refuse(p, "Not found (already removed?)")
                if it.get("scan_id"):
                    touched.setdefault(int(it["scan_id"]), []).append(p)
            else:
                refuse(p, e.strerror or str(e))
            continue
        level, reason = protection(p, st.st_file_attributes, paths.is_real_dir(st))
        if level == "protected":
            refuse(p, "Refused: " + reason)
            continue
        if level == "caution" and not acknowledged:
            refuse(p, "Needs confirmation: " + reason)
            continue
        if it.get("keep"):
            bad = _duplicate_problem(p, st, it["keep"], it.get("scan_id") or 0, deleting)
            if bad:
                refuse(p, "Not deleted: " + bad)
                continue
        real_dir = paths.is_real_dir(st)
        is_link = bool(st.st_file_attributes & 0x400) and not real_dir and bool(st.st_reparse_tag & paths.NAME_SURROGATE)
        m = {"freed": 0, "logical": 0, "longest": len(p)} if is_link else _measure(p, st)
        if mode == "permanent":
            ok, msg = _delete_forever(p, st)
        elif is_link:
            ok, msg = False, "This is a link to another place. Choose 'Delete permanently' to remove just the link"
        else:
            ok, msg = send_to_recycle_bin(p, m["logical"], m["longest"])
        if ok:
            freed += m["freed"]
        results.append({"path": p, "ok": ok, "msg": msg, "size": m["freed"]})
        if it.get("scan_id") and paths.gone(p):
            touched.setdefault(int(it["scan_id"]), []).append(p)
    for sid, gone in touched.items():
        try:
            remove_from_index(sid, gone)
        except Exception as e:  # index update is best effort; a rescan fixes it
            results.append({"path": "", "ok": False, "msg": f"Index update failed: {e}"})
    return {"results": results, "freed": freed, "ok": sum(1 for r in results if r["ok"]),
            "failed": sum(1 for r in results if not r["ok"])}


def remove_from_index(scan_id: int, deleted: list[str]):
    """Drop deleted paths from a snapshot and subtract their sizes from every ancestor folder."""
    from .analytics import get_dir
    con = store.scan_db(scan_id, write=True)
    for p in deleted:
        if not paths.gone(p):
            continue
        d = get_dir(con, path=p)
        if d is not None:
            size, files, ndirs = d["size"], d["files"], d["dirs"] + 1
            cats = json.loads(d["cats"]) if d["cats"] else [0] * C.NCAT
            con.execute("DELETE FROM files WHERE dir BETWEEN ? AND ?", (d["id"], d["last"]))
            con.execute("DELETE FROM dirs WHERE id BETWEEN ? AND ?", (d["id"], d["last"]))
            parent = d["parent"]
        else:
            folder, name = os.path.split(p)
            pd = get_dir(con, path=folder)
            if pd is None:
                continue
            f = con.execute("SELECT id, size, cat FROM files WHERE dir=? AND name=?", (pd["id"], name)).fetchone()
            if f is None:
                continue
            size, files, ndirs = f["size"], 1, 0
            cats = [0] * C.NCAT
            cats[f["cat"]] = f["size"]
            con.execute("DELETE FROM files WHERE id=?", (f["id"],))
            con.execute("UPDATE dirs SET own_size=own_size-?, own_files=own_files-1 WHERE id=?", (size, pd["id"]))
            parent = pd["id"]
        pid = parent
        while pid:
            r = con.execute("SELECT parent, cats FROM dirs WHERE id=?", (pid,)).fetchone()
            if r is None:
                break
            pc = json.loads(r["cats"]) if r["cats"] else [0] * C.NCAT
            pc = [a - b for a, b in zip(pc, cats)]
            con.execute("UPDATE dirs SET size=size-?, files=files-?, dirs=dirs-?, cats=? WHERE id=?",
                        (size, files, ndirs, json.dumps(pc, separators=(",", ":")), pid))
            pid = r["parent"]
    # duplicate groups whose members disappeared
    con.execute("""DELETE FROM dup_groups WHERE (SELECT COUNT(*) FROM files WHERE files.hash = dup_groups.hash) < 2""")
    con.execute("UPDATE dup_groups SET count=(SELECT COUNT(*) FROM files WHERE files.hash=dup_groups.hash)")
    con.execute("UPDATE dup_groups SET wasted=min(wasted, size*(count-1))")
    con.commit()
    from .scanner import cat_totals, compute_stats
    compute_stats(con)
    root = con.execute("SELECT size, files, dirs FROM dirs WHERE id=(SELECT MIN(id) FROM dirs)").fetchone()
    store.update_scan(scan_id, total_size=root["size"], files=root["files"], dirs=root["dirs"] + 1,
                      cats=json.dumps(cat_totals(con)))
    summary = (store.get_scan(scan_id) or {}).get("dup_summary")
    if summary:  # keep the totals on the Duplicate Files page in step
        g = con.execute("SELECT COUNT(*), COALESCE(SUM(count),0), COALESCE(SUM(wasted),0) FROM dup_groups").fetchone()
        summary.update(groups=g[0], files=g[1], wasted=g[2])
        store.update_scan(scan_id, dup_summary=json.dumps(summary))
