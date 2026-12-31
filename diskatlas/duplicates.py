"""Duplicate Detection Engine.

Stages:
  1. group files by exact size (free: comes from the index)
  2. inside each size group, note shared file names (used to rank groups for review, never to decide)
  3. partial hash: first + last 64 KB of each candidate -> drops most false candidates cheaply
  4. full BLAKE2b content hash of the survivors -> files with equal full hashes are duplicates
Cloud-only (OneDrive online-only) files are never read, because reading them would download them.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from . import categories as C
from . import store
from .analytics import join_path
from .paths import long as _long
from .scanner import Cancelled
from .winapi import CLOUD_ONLY_MASK, FA_SYSTEM, set_background_priority

PARTIAL = 64 * 1024
CHUNK = 1024 * 1024


def partial_hash(path: str, size: int) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(_long(path), "rb", buffering=0) as fh:
        h.update(fh.read(PARTIAL))
        if size > 2 * PARTIAL:
            fh.seek(size - PARTIAL)
            h.update(fh.read(PARTIAL))
    return h.hexdigest()


def _full_hash(path: str, job, prog: dict, pause_every: float) -> str:
    h = hashlib.blake2b(digest_size=20)
    with open(_long(path), "rb", buffering=0) as fh:
        while True:
            job.checkpoint()
            b = fh.read(CHUNK)
            if not b:
                break
            h.update(b)
            prog["hashed_bytes"] += len(b)
            if pause_every:
                time.sleep(pause_every)
    return h.hexdigest()


def find_duplicates(scan_id: int, job) -> dict:
    settings = store.get_settings()
    min_size = max(1, int(settings.get("dup_min_size", 1024 * 1024)))
    include_system = settings.get("dup_include_system", False)
    pause = {"full": 0, "balanced": 0.0005, "gentle": 0.004}.get(settings.get("scan_speed"), 0.0005)
    prog = job.prog
    prog.update(stage="Grouping by size", groups=0, candidates=0, checked=0, hashed_bytes=0, total_bytes=0,
                errors=0, skipped_cloud=0, skipped_links=0, duplicates=0, wasted=0)
    store.update_scan(scan_id, dup_status="running")
    con = store.scan_db(scan_id)
    wcon = store.scan_db(scan_id, write=True)
    sys_clause = "" if include_system else f" AND f.cat != {C.SYSTEM} AND NOT (f.attrs & {FA_SYSTEM})"
    sizes = [r[0] for r in con.execute(
        f"SELECT f.size FROM files f WHERE f.size >= ?{sys_clause} GROUP BY f.size HAVING COUNT(*) > 1 ORDER BY size DESC", (min_size,))]
    prog["groups"] = len(sizes)
    set_background_priority(bool(settings["background_io"]))
    try:
        # stage 1+2: candidate list per size
        groups = []
        total = 0
        for size in sizes:
            rows = con.execute(f"SELECT f.id, f.name, f.attrs, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir "
                               f"WHERE f.size=?{sys_clause}", (size,)).fetchall()
            members = []
            for r in rows:
                if r["attrs"] & CLOUD_ONLY_MASK and settings.get("skip_cloud_hash", True):
                    prog["skipped_cloud"] += 1
                    continue
                members.append((r["id"], join_path(r["dpath"], r["name"]), r["name"].lower()))
            if len(members) > 1:
                groups.append((size, members))
                total += size * len(members)
        prog["candidates"] = sum(len(m) for _, m in groups)
        # stage 3: partial hashes
        prog["stage"] = "Quick-checking candidates (first and last 64 KB)"
        survivors = []
        linked: dict[int, int] = {}  # file id -> number of names, for files that have more than one
        for size, members in groups:
            job.checkpoint()
            buckets: dict[str, list] = {}
            seen_ids = set()
            for fid, path, name in members:
                prog["current"] = path
                try:
                    st = os.stat(_long(path), follow_symlinks=False)
                    if st.st_nlink > 1:
                        # hard links are one file with several names: compare it once
                        if (st.st_dev, st.st_ino) in seen_ids:
                            prog["skipped_links"] += 1
                            continue
                        seen_ids.add((st.st_dev, st.st_ino))
                        linked[fid] = st.st_nlink
                    key = partial_hash(path, st.st_size) if size > PARTIAL else None
                except OSError:
                    prog["errors"] += 1
                    continue
                buckets.setdefault(key or "small", []).append((fid, path, name))
                prog["checked"] += 1
            for b in buckets.values():
                if len(b) > 1:
                    survivors.append((size, b))
        prog["total_bytes"] = sum(size * len(b) for size, b in survivors)
        prog["stage"] = "Hashing full contents"
        # stage 4: full hashes; write to the scan db as we go
        wcon.execute("UPDATE files SET hash=NULL WHERE hash IS NOT NULL")
        wcon.execute("DELETE FROM dup_groups")
        wcon.commit()
        gid = 0
        wasted = 0
        dups = 0
        for size, members in survivors:
            job.checkpoint()
            by_hash: dict[str, list] = {}
            for fid, path, name in members:
                prog["current"] = path
                try:
                    hsh = _full_hash(path, job, prog, pause)
                except OSError:
                    prog["errors"] += 1
                    continue
                by_hash.setdefault(hsh, []).append(fid)
            for hsh, ids in by_hash.items():
                # deleting one name of a hard-linked file frees nothing, so only the other copies count
                w = size * (len(ids) - max(1, sum(1 for i in ids if i in linked)))
                if len(ids) > 1 and w > 0:
                    gid += 1
                    wasted += w
                    dups += len(ids)
                    wcon.executemany("UPDATE files SET hash=? WHERE id=?", [(hsh, i) for i in ids])
                    wcon.execute("INSERT INTO dup_groups VALUES(?,?,?,?,?)", (gid, hsh, size, len(ids), w))
            prog["duplicates"] = dups
            prog["wasted"] = wasted
            wcon.commit()  # never hold the write lock while hashing the next group
        wcon.commit()
        summary = {"groups": gid, "files": dups, "wasted": wasted, "min_size": min_size, "finished": time.time(),
                   "errors": prog["errors"], "skipped_cloud": prog["skipped_cloud"]}
        store.update_scan(scan_id, dup_status="complete", dup_summary=json.dumps(summary))
        prog["stage"] = "Done"
        return summary
    except Cancelled:
        wcon.commit()
        store.update_scan(scan_id, dup_status="cancelled")
        raise
    except Exception:
        wcon.rollback()
        store.update_scan(scan_id, dup_status="failed")
        raise
    finally:
        set_background_priority(False)


def dup_groups(scan_id: int, offset=0, limit=100, sort="wasted", q="") -> dict:
    con = store.scan_db(scan_id)
    order = {"wasted": "wasted DESC", "size": "size DESC", "count": "count DESC"}.get(sort, "wasted DESC")
    where, args = "", []
    if q:
        where = "WHERE hash IN (SELECT hash FROM files WHERE hash IS NOT NULL AND name LIKE ?)"
        args.append(f"%{q}%")
    groups = con.execute(f"SELECT * FROM dup_groups {where} ORDER BY {order} LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
    total = con.execute(f"SELECT COUNT(*), COALESCE(SUM(wasted),0), COALESCE(SUM(count),0) FROM dup_groups {where}", args).fetchone()
    out = []
    for g in groups:
        files = con.execute("SELECT f.*, d.path AS dpath FROM files f JOIN dirs d ON d.id=f.dir WHERE f.hash=? ORDER BY f.mtime",
                            (g["hash"],)).fetchall()
        items = []
        for r in files:
            items.append({"id": r["id"], "name": r["name"], "path": join_path(r["dpath"], r["name"]), "folder": r["dpath"],
                          "size": r["size"], "mtime": r["mtime"], "ctime": r["ctime"], "attrs": r["attrs"], "cat": r["cat"]})
        names = {i["name"].lower() for i in items}
        out.append({"gid": g["gid"], "hash": g["hash"], "size": g["size"], "count": g["count"], "wasted": g["wasted"],
                    "same_name": len(names) == 1, "files": items})
    return {"groups": out, "total": total[0], "wasted": total[1], "files": total[2], "offset": offset}
