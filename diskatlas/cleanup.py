"""Cleanup Manager: finds space-recovery candidates and deletes only what the user confirmed.

Safety model
  safe     - regenerated automatically or explicitly temporary (temp folders, Recycle Bin)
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
from . import store
from .analytics import join_path
from .winapi import FA_HIDDEN, FA_SYSTEM, known_folders, recycle_bin_info, send_to_recycle_bin

DAY = 86400
LIMIT = 400

CACHE_NAMES = ("cache", "code cache", "gpucache", "shadercache", "dxcache", "d3dscache", "cachestorage", "service worker",
               "inetcache", "npm-cache", "glcache", "crashpad", "crashdumps")


def _norm(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)).rstrip("\\")


def protection(path: str, attrs: int = 0, is_dir: bool = False) -> tuple[str, str]:
    """Return (level, reason) for a path. level in protected | caution | ok."""
    kf = known_folders()
    p = _norm(path)
    drive = os.path.splitdrive(p)[0]
    if p == drive or p == drive + "\\" or len(p) <= 3:
        return "protected", "Drive root"
    win = _norm(kf["windir"])
    if p == win or p.startswith(win + "\\"):
        return "protected", "Inside the Windows folder - use Windows Disk Cleanup / Storage Sense instead"
    low = p.lower()
    for marker in ("\\system volume information", "\\$recycle.bin", "\\recovery", "\\$winreagent", "\\boot", "\\efi"):
        if low == drive.lower() + marker or low.startswith(drive.lower() + marker + "\\"):
            if marker == "\\$recycle.bin":
                return "protected", "Recycle Bin internals - use 'Empty Recycle Bin' instead"
            return "protected", "Windows volume / recovery data"
    base = os.path.basename(low)
    if os.path.dirname(low).rstrip("\\") == drive.lower() and base in C.SYSTEM_ROOT_FILES:
        return "protected", "Windows page/hibernation/swap file"
    if attrs & FA_SYSTEM:
        return "protected", "Marked as a system file"
    critical = [kf["program_files"], kf["program_files_x86"], kf["program_data"], kf["home"], kf["appdata"],
                kf["localappdata"], kf["documents"], kf["desktop"], kf["downloads"]]
    if any(p == _norm(c) for c in critical if c):
        return "protected", "Top-level system or profile folder"
    for c, why in ((kf["program_files"], "installed program"), (kf["program_files_x86"], "installed program"),
                   (kf["program_data"], "shared application data")):
        if c and p.startswith(_norm(c) + "\\"):
            return "caution", f"Part of an {why} - uninstall it from Windows Settings instead if you no longer need it" \
                if "program" in why else f"Contains {why}; apps may stop working"
    for c in (kf["appdata"], kf["localappdata"]):
        if c and p.startswith(_norm(c) + "\\"):
            tmp = _norm(kf["temp"])
            if p.startswith(tmp + "\\"):
                return "ok", "Temporary folder"
            if any(seg in CACHE_NAMES for seg in low.split("\\")):
                return "caution", "Application cache - usually rebuilt automatically; close the app first"
            return "caution", "Application data - settings, saves or logins may be lost"
    if attrs & FA_HIDDEN:
        return "caution", "Hidden file or folder"
    return "ok", ""


def _item(kind, path, size, reason, safety, scan_id, *, id=None, mtime=None, extra=None, files=None):
    level, why = protection(path, 0, kind == "dir")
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
            it = _item("file", path, r["size"], "Installer not modified for over 30 days - the program is usually already "
                       "installed and the installer can be downloaded again", "safe" if "\\downloads\\" in low else "review",
                       sid, id=r["id"], mtime=r["mtime"])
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
                                             "safety": "review", "scan_id": sid, "gid": g["gid"], "count": g["count"]})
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
    total = sum(g["total"] for g in out if g["key"] not in ("large",))
    return {"groups": out, "total": total, "safe": sum(g["safe"] for g in out)}


# ---------------------------------------------------------------- deletion

def review(paths: list[str]) -> list[dict]:
    """Classify a deletion request before anything happens."""
    out = []
    for p in paths:
        try:
            st = os.stat(p, follow_symlinks=False)
            attrs = st.st_file_attributes
            exists, is_dir = True, stat.S_ISDIR(st.st_mode)
        except OSError:
            attrs, exists, is_dir = 0, False, False
        level, reason = protection(p, attrs, is_dir)
        out.append({"path": p, "exists": exists, "is_dir": is_dir, "level": level, "reason": reason})
    return out


def delete_items(items: list[dict], mode: str, acknowledged: bool) -> dict:
    """items: [{path, scan_id?}]; mode recycle|permanent. Protected paths are always refused;
    caution paths require acknowledged=True."""
    results = []
    freed = 0
    touched: dict[int, list] = {}
    for it in items:
        p = it["path"]
        try:
            st = os.stat(p, follow_symlinks=False)
            attrs = st.st_file_attributes
            is_dir = stat.S_ISDIR(st.st_mode) and not (attrs & 0x400)
        except OSError:
            results.append({"path": p, "ok": False, "msg": "Not found (already removed?)"})
            if it.get("scan_id"):
                touched.setdefault(int(it["scan_id"]), []).append(p)
            continue
        level, reason = protection(p, attrs, is_dir)
        if level == "protected":
            results.append({"path": p, "ok": False, "msg": "Refused: " + reason})
            continue
        if level == "caution" and not acknowledged:
            results.append({"path": p, "ok": False, "msg": "Needs confirmation: " + reason})
            continue
        size = _measure(p) if is_dir else st.st_size
        if mode == "permanent":
            try:
                if is_dir:
                    errs = []
                    shutil.rmtree(p, onerror=lambda f, path, e: errs.append(path))
                    ok = not os.path.exists(p)
                    msg = "Deleted permanently" if ok else f"Partly deleted; {len(errs)} items in use or protected"
                else:
                    os.remove(p)
                    ok, msg = True, "Deleted permanently"
            except OSError as e:
                ok, msg = False, e.strerror or str(e)
        else:
            ok, msg = send_to_recycle_bin(p)
        if ok:
            freed += size
        results.append({"path": p, "ok": ok, "msg": msg, "size": size})
        if it.get("scan_id") and (ok or os.path.exists(p) is False):
            touched.setdefault(int(it["scan_id"]), []).append(p)
    for sid, paths in touched.items():
        try:
            remove_from_index(sid, paths)
        except Exception as e:  # index update is best effort; a rescan fixes it
            results.append({"path": "", "ok": False, "msg": f"Index update failed: {e}"})
    return {"results": results, "freed": freed, "ok": sum(1 for r in results if r["ok"]),
            "failed": sum(1 for r in results if not r["ok"])}


def _measure(path: str) -> int:
    total = 0
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


def remove_from_index(scan_id: int, paths: list[str]):
    """Drop deleted paths from a snapshot and subtract their sizes from every ancestor folder."""
    from .analytics import get_dir
    con = store.scan_db(scan_id, write=True)
    for p in paths:
        if os.path.exists(p):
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
    con.execute("""UPDATE dup_groups SET count=(SELECT COUNT(*) FROM files WHERE files.hash=dup_groups.hash),
                   wasted=size*((SELECT COUNT(*) FROM files WHERE files.hash=dup_groups.hash)-1)""")
    con.commit()
    from .scanner import cat_totals, compute_stats
    compute_stats(con)
    root = con.execute("SELECT size, files, dirs FROM dirs WHERE id=(SELECT MIN(id) FROM dirs)").fetchone()
    store.update_scan(scan_id, total_size=root["size"], files=root["files"], dirs=root["dirs"] + 1,
                      cats=json.dumps(cat_totals(con)))
