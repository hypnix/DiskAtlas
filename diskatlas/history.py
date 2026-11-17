"""Historical Comparison Engine: diff two snapshots and build storage-over-time series."""
from __future__ import annotations

import json
import sqlite3
import time

from . import categories as C
from . import store

TOP = 300
PATH_SQL = r"CASE WHEN substr(d.path, -1) = '\' THEN d.path || f.name ELSE d.path || '\' || f.name END"


def compare(a_id: int, b_id: int, job=None) -> dict:
    """a = older snapshot, b = newer. Folders are matched by path, files by folder path + name."""
    cached = store.catalog().execute("SELECT result FROM compares WHERE a=? AND b=?", (a_id, b_id)).fetchone()
    if cached:
        return json.loads(cached[0])
    sa, sb = store.get_scan(a_id), store.get_scan(b_id)
    if not sa or not sb:
        raise KeyError("Snapshot not found")
    prog = job.prog if job else {}
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("ATTACH DATABASE ? AS a", (store.scan_path(a_id),))
    con.execute("ATTACH DATABASE ? AS b", (store.scan_path(b_id),))
    con.execute("PRAGMA temp_store=MEMORY")

    def step(name):
        prog["stage"] = name
        if job:
            job.checkpoint()

    step("Matching folders")
    ra = con.execute("SELECT size, files, dirs FROM a.dirs WHERE id=(SELECT MIN(id) FROM a.dirs)").fetchone()
    rb = con.execute("SELECT size, files, dirs FROM b.dirs WHERE id=(SELECT MIN(id) FROM b.dirs)").fetchone()
    grown = [dict(r) for r in con.execute(f"""
        SELECT bd.id AS id, bd.path AS path, ad.size AS before, bd.size AS after, bd.size - ad.size AS delta, bd.depth AS depth,
               bd.files - ad.files AS dfiles
        FROM b.dirs bd JOIN a.dirs ad ON ad.path = bd.path
        WHERE bd.size != ad.size ORDER BY delta DESC LIMIT {TOP * 4}""")]
    shrunk = [dict(r) for r in con.execute(f"""
        SELECT bd.id AS id, bd.path AS path, ad.size AS before, bd.size AS after, bd.size - ad.size AS delta, bd.depth AS depth,
               bd.files - ad.files AS dfiles
        FROM b.dirs bd JOIN a.dirs ad ON ad.path = bd.path
        WHERE bd.size < ad.size ORDER BY delta ASC LIMIT {TOP * 4}""")]
    grown = _prune_ancestors([g for g in grown if g["delta"] > 0])
    shrunk = _prune_ancestors(shrunk)
    new_dirs = [dict(r) for r in con.execute(f"""
        SELECT bd.id AS id, bd.path AS path, bd.size AS size, bd.files AS files FROM b.dirs bd
        WHERE NOT EXISTS (SELECT 1 FROM a.dirs ad WHERE ad.path = bd.path)
          AND NOT EXISTS (SELECT 1 FROM b.dirs p WHERE p.id = bd.parent AND NOT EXISTS (SELECT 1 FROM a.dirs q WHERE q.path = p.path))
        ORDER BY bd.size DESC LIMIT {TOP}""")]
    gone_dirs = [dict(r) for r in con.execute(f"""
        SELECT ad.path AS path, ad.size AS size, ad.files AS files FROM a.dirs ad
        WHERE NOT EXISTS (SELECT 1 FROM b.dirs bd WHERE bd.path = ad.path)
          AND NOT EXISTS (SELECT 1 FROM a.dirs p WHERE p.id = ad.parent AND NOT EXISTS (SELECT 1 FROM b.dirs q WHERE q.path = p.path))
        ORDER BY ad.size DESC LIMIT {TOP}""")]
    step("Indexing files of the older snapshot")
    con.execute(f"CREATE TEMP TABLE fa AS SELECT {PATH_SQL} AS p, f.size AS size, f.mtime AS mtime "
                "FROM a.files f JOIN a.dirs d ON d.id=f.dir")
    con.execute("CREATE INDEX temp.fa_p ON fa(p)")
    if job:
        job.checkpoint()
    step("Indexing files of the newer snapshot")
    con.execute(f"CREATE TEMP TABLE fb AS SELECT {PATH_SQL} AS p, f.size AS size, f.mtime AS mtime, f.id AS id "
                "FROM b.files f JOIN b.dirs d ON d.id=f.dir")
    con.execute("CREATE INDEX temp.fb_p ON fb(p)")
    step("Comparing files")
    new_cnt = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM fb WHERE NOT EXISTS (SELECT 1 FROM fa WHERE fa.p=fb.p)").fetchone()
    del_cnt = con.execute("SELECT COUNT(*), COALESCE(SUM(size),0) FROM fa WHERE NOT EXISTS (SELECT 1 FROM fb WHERE fb.p=fa.p)").fetchone()
    mod_cnt = con.execute("SELECT COUNT(*), COALESCE(SUM(fb.size - fa.size),0) FROM fb JOIN fa ON fa.p=fb.p "
                          "WHERE fb.size != fa.size OR abs(fb.mtime - fa.mtime) > 2").fetchone()
    new_files = [dict(r) for r in con.execute(f"SELECT p AS path, size, mtime, id FROM fb WHERE NOT EXISTS "
                                              f"(SELECT 1 FROM fa WHERE fa.p=fb.p) ORDER BY size DESC LIMIT {TOP}")]
    del_files = [dict(r) for r in con.execute(f"SELECT p AS path, size, mtime FROM fa WHERE NOT EXISTS "
                                              f"(SELECT 1 FROM fb WHERE fb.p=fa.p) ORDER BY size DESC LIMIT {TOP}")]
    mod_files = [dict(r) for r in con.execute(f"""SELECT fb.p AS path, fa.size AS before, fb.size AS after,
        fb.size - fa.size AS delta, fb.mtime AS mtime, fb.id AS id FROM fb JOIN fa ON fa.p=fb.p
        WHERE fb.size != fa.size OR abs(fb.mtime - fa.mtime) > 2 ORDER BY abs(fb.size - fa.size) DESC LIMIT {TOP}""")]
    ca = sa.get("cats") or [0] * C.NCAT
    cb = sb.get("cats") or [0] * C.NCAT
    cats = [{"cat": i, "name": C.CATEGORIES[i], "color": C.COLORS[i], "before": ca[i], "after": cb[i], "delta": cb[i] - ca[i]}
            for i in range(C.NCAT)]
    con.close()
    result = {
        "a": {"id": a_id, "finished": sa["finished"], "root": sa["root"]},
        "b": {"id": b_id, "finished": sb["finished"], "root": sb["root"]},
        "before": {"size": ra["size"], "files": ra["files"], "dirs": ra["dirs"]},
        "after": {"size": rb["size"], "files": rb["files"], "dirs": rb["dirs"]},
        "drive_used_before": (sa["drive_total"] or 0) - (sa["drive_free"] or 0) if sa["drive_total"] else None,
        "drive_used_after": (sb["drive_total"] or 0) - (sb["drive_free"] or 0) if sb["drive_total"] else None,
        "new": {"count": new_cnt[0], "size": new_cnt[1], "items": new_files},
        "deleted": {"count": del_cnt[0], "size": del_cnt[1], "items": del_files},
        "modified": {"count": mod_cnt[0], "delta": mod_cnt[1], "items": mod_files},
        "grown": grown[:TOP], "shrunk": shrunk[:TOP], "new_dirs": new_dirs, "gone_dirs": gone_dirs, "cats": cats,
        "gained": new_cnt[1] + max(0, sum(m["delta"] for m in mod_files if m["delta"] > 0)),
        "removed": del_cnt[1],
    }
    with store._catalog_lock:
        cat = store.catalog()
        cat.execute("INSERT OR REPLACE INTO compares VALUES(?,?,?,?)", (a_id, b_id, time.time(), json.dumps(result)))
        cat.commit()
    return result


def _prune_ancestors(rows: list[dict]) -> list[dict]:
    """Keep the most specific folders: drop a folder when a listed sub-folder explains >= 80% of its change."""
    rows = sorted(rows, key=lambda r: -abs(r["delta"]))
    out = []
    paths = [r["path"].lower().rstrip("\\") + "\\" for r in rows]
    for i, r in enumerate(rows):
        pre = paths[i]
        explained = max((abs(o["delta"]) for j, o in enumerate(rows) if j != i and paths[j].startswith(pre) and paths[j] != pre),
                        default=0)
        r["specific"] = explained < 0.8 * abs(r["delta"])
        out.append(r)
    return out


def trends(drive: str | None = None, root: str | None = None) -> dict:
    cat = store.catalog()
    q = "SELECT ts, drive, total, free FROM usage"
    args = []
    if drive:
        q += " WHERE drive=?"
        args.append(drive.rstrip(":\\")[:1].upper())
    q += " ORDER BY ts"
    usage = [dict(r) for r in cat.execute(q, args)]
    scans = []
    for s in reversed(store.list_scans("complete")):
        if root and s["root"].lower().rstrip("\\") != root.lower().rstrip("\\"):
            continue
        scans.append({"id": s["id"], "root": s["root"], "finished": s["finished"], "size": s["total_size"], "files": s["files"],
                      "dirs": s["dirs"], "cats": s.get("cats"), "kind": s["kind"],
                      "drive_used": (s["drive_total"] - s["drive_free"]) if s["drive_total"] else None})
    return {"usage": usage, "scans": scans, "categories": C.CATEGORIES, "colors": C.COLORS}
