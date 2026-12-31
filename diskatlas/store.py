"""SQLite storage.

Layout:
  catalog.db           - list of scans, drive usage samples, settings, cached comparisons
  scans/scan_<id>.db   - one database per scan snapshot (dirs + files + precomputed stats)
Both live in %LOCALAPPDATA%\\DiskAtlas (or DISKATLAS_DATA), apart from the program, so updates never touch them.

Folders get ids in depth-first order, and each folder records `last`, the highest id inside it. So
"everything under folder X" is the contiguous range id BETWEEN X.id AND X.last, which turns subtree
queries (largest files in a folder, extension breakdown of a folder, search within a folder) into
index range scans instead of recursive queries.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD_DATA_DIR = os.path.join(ROOT, "data")  # before 1.2 scans were kept next to the program
DATA_DIR = os.environ.get("DISKATLAS_DATA") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"), "DiskAtlas")
SCAN_DIR = os.path.join(DATA_DIR, "scans")

CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS scans(
  id INTEGER PRIMARY KEY AUTOINCREMENT, root TEXT NOT NULL, drive TEXT, kind TEXT DEFAULT 'full', base_scan INTEGER,
  subtree TEXT, started REAL, finished REAL, status TEXT, total_size INTEGER DEFAULT 0, files INTEGER DEFAULT 0,
  dirs INTEGER DEFAULT 0, errors INTEGER DEFAULT 0, links INTEGER DEFAULT 0, db_file TEXT, drive_total INTEGER,
  drive_free INTEGER, cats TEXT, dup_status TEXT, dup_summary TEXT, message TEXT, duration REAL);
CREATE TABLE IF NOT EXISTS usage(ts REAL, drive TEXT, total INTEGER, free INTEGER);
CREATE INDEX IF NOT EXISTS usage_drive ON usage(drive, ts);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS compares(a INTEGER, b INTEGER, created REAL, result TEXT, PRIMARY KEY(a, b));
"""

SCAN_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS dirs(
  id INTEGER PRIMARY KEY, parent INTEGER, last INTEGER, depth INTEGER, name TEXT, path TEXT,
  size INTEGER, files INTEGER, dirs INTEGER, own_size INTEGER, own_files INTEGER,
  mtime REAL, ctime REAL, attrs INTEGER, flags INTEGER, cats TEXT, err TEXT);
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY, dir INTEGER, name TEXT, ext TEXT, size INTEGER, mtime REAL, ctime REAL, atime REAL,
  attrs INTEGER, cat INTEGER, hash TEXT, lsize INTEGER);
CREATE TABLE IF NOT EXISTS errors(path TEXT, msg TEXT);
CREATE TABLE IF NOT EXISTS cat_stats(cat INTEGER PRIMARY KEY, size INTEGER, files INTEGER, folders INTEGER,
  largest_file INTEGER, largest_file_size INTEGER, largest_dir INTEGER, largest_dir_size INTEGER);
CREATE TABLE IF NOT EXISTS ext_stats(ext TEXT PRIMARY KEY, size INTEGER, files INTEGER, largest INTEGER, cat INTEGER);
CREATE TABLE IF NOT EXISTS hist(kind TEXT, bucket INTEGER, size INTEGER, files INTEGER, PRIMARY KEY(kind, bucket));
CREATE TABLE IF NOT EXISTS dup_groups(gid INTEGER PRIMARY KEY, hash TEXT, size INTEGER, count INTEGER, wasted INTEGER);
"""

SCAN_INDEXES = """
CREATE INDEX IF NOT EXISTS files_dir ON files(dir);
CREATE INDEX IF NOT EXISTS files_size ON files(size DESC);
CREATE INDEX IF NOT EXISTS files_ext ON files(ext, size DESC);
CREATE INDEX IF NOT EXISTS files_cat ON files(cat, size DESC);
CREATE INDEX IF NOT EXISTS files_hash ON files(hash) WHERE hash IS NOT NULL;
CREATE INDEX IF NOT EXISTS dirs_parent ON dirs(parent, size DESC);
CREATE INDEX IF NOT EXISTS dirs_path ON dirs(path);
CREATE INDEX IF NOT EXISTS dirs_size ON dirs(size DESC);
"""

DEFAULT_SETTINGS = {
    "scan_speed": "balanced",       # full | balanced | gentle
    "background_io": False,         # lower CPU + disk priority while scanning; up to several times slower
    "skip_cloud_hash": True,        # never read cloud-only (OneDrive) files when hashing
    "dup_min_size": 1024 * 1024,    # ignore files smaller than this for duplicates
    "dup_include_system": False,
    "delete_mode": "recycle",       # recycle | permanent
    "large_file_threshold": 1024 ** 3,
    "unused_days": 180,
    "keep_scans": 5,
}

SETTING_RANGES = {"dup_min_size": (1, 1 << 50), "large_file_threshold": (1, 1 << 50), "unused_days": (30, 36500), "keep_scans": (1, 200)}
SETTING_CHOICES = {"scan_speed": ("full", "balanced", "gentle"), "delete_mode": ("recycle", "permanent")}


def check_setting(key: str, value):
    """Return the value if it is usable, else raise ValueError."""
    if key in SETTING_CHOICES:
        if value in SETTING_CHOICES[key]:
            return value
    elif key in SETTING_RANGES:
        low, high = SETTING_RANGES[key]
        if isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high:
            return int(value)
    elif isinstance(value, bool):
        return value
    raise ValueError(f"Not a valid value for {key}: {value!r}")


_local = threading.local()
_catalog_lock = threading.RLock()


def move_old_data():
    """Bring scans saved by versions before 1.2 to the new data folder. If that is not possible right now (still in
    use, other drive full), keep using them where they are: scans are never left behind or half moved."""
    global DATA_DIR, SCAN_DIR
    if os.environ.get("DISKATLAS_DATA") or not os.path.isfile(os.path.join(OLD_DATA_DIR, "catalog.db")):
        return
    if os.path.exists(os.path.join(DATA_DIR, "catalog.db")):
        return  # the new folder is already in use
    try:
        os.makedirs(os.path.dirname(DATA_DIR), exist_ok=True)
        if os.path.isdir(DATA_DIR):
            os.rmdir(DATA_DIR)  # only succeeds when empty
        try:
            os.rename(OLD_DATA_DIR, DATA_DIR)  # same drive: one step, all or nothing
        except OSError as e:
            if e.winerror != 17:  # 17 = different drive
                raise
            part = DATA_DIR + ".moving"
            shutil.rmtree(part, ignore_errors=True)
            shutil.copytree(OLD_DATA_DIR, part)
            os.rename(part, DATA_DIR)  # the originals stay as a backup
    except OSError:
        DATA_DIR = OLD_DATA_DIR
        SCAN_DIR = os.path.join(DATA_DIR, "scans")


def ensure_dirs():
    os.makedirs(SCAN_DIR, exist_ok=True)


def catalog() -> sqlite3.Connection:
    con = getattr(_local, "catalog", None)
    if con is None:
        ensure_dirs()
        con = sqlite3.connect(os.path.join(DATA_DIR, "catalog.db"), timeout=30, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(CATALOG_SCHEMA)
        _local.catalog = con
    return con


def get_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    for row in catalog().execute("SELECT key, value FROM settings"):
        try:
            if row["key"] in DEFAULT_SETTINGS:
                s[row["key"]] = check_setting(row["key"], json.loads(row["value"]))
        except ValueError:
            pass
    return s


def set_settings(values: dict) -> dict:
    values = {k: check_setting(k, v) for k, v in values.items() if k in DEFAULT_SETTINGS}
    with _catalog_lock:
        con = catalog()
        for k, v in values.items():
            if k in DEFAULT_SETTINGS:
                con.execute("INSERT OR REPLACE INTO settings VALUES(?, ?)", (k, json.dumps(v)))
        con.commit()
    return get_settings()


def scan_path(scan_id: int) -> str:
    return os.path.join(SCAN_DIR, f"scan_{scan_id}.db")


def create_scan_db(path: str) -> sqlite3.Connection:
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path, timeout=60, check_same_thread=False)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")
    con.execute("PRAGMA cache_size=-65536")
    con.execute("PRAGMA temp_store=MEMORY")
    con.executescript(SCAN_SCHEMA)
    return con


def finalize_journal(con: sqlite3.Connection):
    con.commit()
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")


def scan_db(scan_id: int, write: bool = False) -> sqlite3.Connection:
    """This thread's connection to a scan database. It stays open until release_connections(), which every
    request and job calls when it ends, because Windows cannot delete a database that is open."""
    cache = getattr(_local, "scans", None)
    if cache is None:
        cache = _local.scans = {}
    key = (scan_id, write)
    if key in cache:
        return cache[key]
    path = scan_path(scan_id)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Scan {scan_id} database is missing")
    con = sqlite3.connect(path, timeout=60, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA cache_size=-32768")
    con.execute("PRAGMA temp_store=MEMORY")
    cache[key] = con
    return con


def release_connections():
    """Close this thread's scan databases (uncommitted changes are undone)."""
    for scan_id in {k[0] for k in getattr(_local, "scans", None) or {}}:
        drop_scan_connections(scan_id)


def sweep_orphans():
    """Remove snapshot files that are no longer in the catalog (they were in use when their scan was deleted)."""
    known = {f"scan_{r[0]}.db" for r in catalog().execute("SELECT id FROM scans")}
    for name in os.listdir(SCAN_DIR):
        m = re.fullmatch(r"(scan_\d+\.db)(-wal|-shm|-journal)?", name)
        if m and m.group(1) not in known:
            try:
                os.remove(os.path.join(SCAN_DIR, name))
            except OSError:
                pass  # still in use; the next sweep gets it


def drop_scan_connections(scan_id: int):
    cache = getattr(_local, "scans", None) or {}
    for key in [k for k in cache if k[0] == scan_id]:
        try:
            cache.pop(key).close()
        except Exception:
            pass


# ---------------------------------------------------------------- catalog helpers

def new_scan(root: str, kind: str = "full", base_scan: int | None = None, subtree: str | None = None,
             drive_total: int | None = None, drive_free: int | None = None) -> int:
    drive = root[:2].upper() if len(root) >= 2 and root[1] == ":" else root
    with _catalog_lock:
        con = catalog()
        cur = con.execute(
            "INSERT INTO scans(root, drive, kind, base_scan, subtree, started, status, drive_total, drive_free) "
            "VALUES(?,?,?,?,?,?,?,?,?)", (root, drive, kind, base_scan, subtree, time.time(), "running", drive_total, drive_free))
        sid = cur.lastrowid
        con.execute("UPDATE scans SET db_file=? WHERE id=?", (os.path.basename(scan_path(sid)), sid))
        con.commit()
    return sid


def update_scan(scan_id: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with _catalog_lock:
        con = catalog()
        con.execute(f"UPDATE scans SET {cols} WHERE id=?", (*fields.values(), scan_id))
        con.commit()


def get_scan(scan_id: int) -> dict | None:
    row = catalog().execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
    return scan_row(row) if row else None


def scan_row(row) -> dict:
    d = dict(row)
    for k in ("cats", "dup_summary"):
        if d.get(k):
            try:
                d[k] = json.loads(d[k])
            except Exception:
                d[k] = None
    return d


def list_scans(status: str | None = None) -> list[dict]:
    q = "SELECT * FROM scans"
    args: tuple = ()
    if status:
        q += " WHERE status=?"
        args = (status,)
    q += " ORDER BY id DESC"
    return [scan_row(r) for r in catalog().execute(q, args)]


def latest_scans_by_root() -> dict[str, dict]:
    """Most recent completed scan for every scanned root (drive or folder)."""
    out: dict[str, dict] = {}
    for s in list_scans("complete"):
        key = s["root"].rstrip("\\").lower()
        if key not in out:
            out[key] = s
    return out


def delete_scan(scan_id: int):
    drop_scan_connections(scan_id)
    with _catalog_lock:
        con = catalog()
        con.execute("DELETE FROM scans WHERE id=?", (scan_id,))
        con.execute("DELETE FROM compares WHERE a=? OR b=?", (scan_id, scan_id))
        con.commit()
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = scan_path(scan_id) + suffix
        for _ in range(5):
            try:
                if os.path.exists(p):
                    os.remove(p)
                break
            except PermissionError:
                time.sleep(0.2)


def record_usage(drives: list[dict]):
    now = time.time()
    with _catalog_lock:
        con = catalog()
        for d in drives:
            if d.get("ready") and d.get("total"):
                last = con.execute("SELECT ts, free FROM usage WHERE drive=? ORDER BY ts DESC LIMIT 1", (d["letter"],)).fetchone()
                # one sample per 30 min unless free space moved by more than 100 MB
                if last and now - last["ts"] < 1800 and abs(last["free"] - d["free"]) < 100 * 1024 ** 2:
                    continue
                con.execute("INSERT INTO usage VALUES(?,?,?,?)", (now, d["letter"], d["total"], d["free"]))
        con.commit()
