"""Local HTTP API + static frontend. Binds to 127.0.0.1 only.

The page itself only opens with a random key in its address that changes on every launch, so other programs
and other Windows accounts on this PC cannot get in. Every /api call must also carry the per-launch token
embedded in that page, and the Host header must be localhost, so web pages open in a browser cannot drive the
app (no cross-site requests, no DNS rebinding). That matters because this API can delete files.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import analytics as A
from . import categories as C
from . import cleanup, duplicates, history, instance, store
from .jobs import FuncJob, ScanJob, manager
from .scanner import AGE_LABELS, SIZE_LABELS
from .winapi import (copy_to_clipboard, detect_drives, empty_recycle_bin, known_folders, logical_drives, open_path,
                     recycle_bin_info, reveal_in_explorer, show_properties)

WEB = os.path.join(store.ROOT, "web")
TOKEN = secrets.token_urlsafe(24)
KEY = secrets.token_urlsafe(24)
VERSION = "1.2.0"
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


def _int(q, key, default=None):
    v = q.get(key)
    if v in (None, "", "null", "undefined"):
        return default
    try:
        return int(v)
    except ValueError:
        raise ApiError(f"Bad number for {key}")


def _scan(q) -> int:
    sid = _int(q, "scan")
    if not sid:
        raise ApiError("No scan selected", 400)
    s = store.get_scan(sid)
    if not s:
        raise ApiError("That scan no longer exists", 404)
    return sid


# ---------------------------------------------------------------- handlers

def h_meta(q, body):
    return {"version": VERSION, "categories": C.CATEGORIES, "colors": C.COLORS,
            "descriptions": [C.DESCRIPTIONS[i] for i in range(C.NCAT)], "size_labels": SIZE_LABELS,
            "age_labels": AGE_LABELS, "folders": known_folders(), "settings": store.get_settings(),
            "data_dir": store.DATA_DIR}


def h_drives(q, body):
    res = detect_drives(with_hardware=q.get("hw", "1") != "0")
    latest = store.latest_scans_by_root()
    for d in res["drives"]:
        s = latest.get(d["root"].rstrip("\\").lower())
        d["scan"] = s
        if d["ready"] and d["drive_type"] in ("fixed", "removable"):
            d["recycle"] = recycle_bin_info(d["root"])
    store.record_usage(res["drives"])
    return res


def h_scans(q, body):
    return {"scans": store.list_scans()}


def h_scan_delete(q, body):
    sid = int(body["scan"])
    if manager.uses_scan(sid):
        raise ApiError("That scan is busy")
    store.delete_scan(sid)
    return {"ok": True}


def h_scan_start(q, body):
    root = (body.get("root") or "").strip().strip('"')
    if not root:
        raise ApiError("Choose a drive or folder to scan")
    if len(root) == 2 and root[1] == ":":
        root += "\\"
    if not os.path.isdir(root):
        raise ApiError(f"Folder not found: {root}")
    job = manager.submit(ScanJob(root))
    return job.to_dict()


def h_rescan(q, body):
    sid, dir_id = int(body["scan"]), int(body["dir"])
    con = store.scan_db(sid)
    d = con.execute("SELECT id, path, parent FROM dirs WHERE id=?", (dir_id,)).fetchone()
    if d is None:
        raise ApiError("Folder not in scan")
    scan = store.get_scan(sid)
    if not d["parent"]:  # the root: a fresh full scan
        return manager.submit(ScanJob(scan["root"])).to_dict()
    return manager.submit(ScanJob(d["path"], subtree_of=sid, dir_id=dir_id)).to_dict()


def h_jobs(q, body):
    return {"jobs": manager.list()}


def h_job_action(q, body):
    job = manager.get(int(body["job"]))
    if not job:
        raise ApiError("No such job", 404)
    act = body.get("action")
    if act == "pause":
        job.pause()
    elif act == "resume":
        job.resume()
    elif act == "cancel":
        manager.cancel(job.id)
    else:
        raise ApiError("Unknown action")
    return job.to_dict()


def h_dir(q, body):
    sid = _scan(q)
    try:
        return A.dir_info(sid, _int(q, "id"), q.get("path"))
    except KeyError as e:
        raise ApiError(str(e), 404)


def h_children(q, body):
    sid = _scan(q)
    return A.children(sid, _int(q, "id"), q.get("sort", "size"), q.get("order", "desc"), _int(q, "offset", 0),
                      min(1000, _int(q, "limit", 200)), q.get("q", ""))


def h_subdirs(q, body):
    return {"items": A.subdirs(_scan(q), _int(q, "id"))}


def h_treemap(q, body):
    try:
        return A.treemap(_scan(q), _int(q, "id"), depth=min(5, _int(q, "depth", 3)))
    except KeyError as e:
        raise ApiError(str(e), 404)


def h_cats(q, body):
    return {"items": A.cat_stats(_scan(q), _int(q, "id"))}


def h_exts(q, body):
    return {"items": A.ext_stats(_scan(q), _int(q, "id"), q.get("sort", "size"), _int(q, "limit", 3000))}


def h_hist(q, body):
    return {"items": A.histogram(_scan(q), q.get("kind", "size"), _int(q, "id"))}


def h_heavy(q, body):
    sid = _scan(q)
    mode = q.get("mode", "own")
    if mode == "depth":
        return {"items": A.largest_dirs_at_depth(sid, _int(q, "levels", 2), _int(q, "limit", 30), _int(q, "id"))}
    return {"items": A.heavy_dirs(sid, _int(q, "id"), _int(q, "limit", 50), mode)}


def h_search(q, body):
    sid = int(body.get("scan") or 0)
    if not sid or not store.get_scan(sid):
        raise ApiError("No scan selected")
    return A.search(sid, body.get("filters") or {}, body.get("sort", "size"), body.get("order", "desc"),
                    int(body.get("offset", 0)), min(1000, int(body.get("limit", 200))), body.get("count", True))


def h_search_dirs(q, body):
    return {"items": A.search_dirs(_scan(q), q.get("q", ""), _int(q, "limit", 50))}


def h_file(q, body):
    try:
        return A.file_detail(_scan(q), _int(q, "id"))
    except KeyError as e:
        raise ApiError(str(e), 404)


def h_errors(q, body):
    sid = _scan(q)
    con = store.scan_db(sid)
    rows = con.execute("SELECT path, msg FROM errors ORDER BY path LIMIT ? OFFSET ?",
                       (_int(q, "limit", 500), _int(q, "offset", 0))).fetchall()
    total = con.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
    links = con.execute("SELECT path, err FROM dirs WHERE flags & 1 ORDER BY path LIMIT 500").fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "links": [dict(r) for r in links]}


def h_dups_run(q, body):
    sid = int(body["scan"])
    if manager.active_for_scan(sid, "dups"):
        raise ApiError("Duplicate detection is already running for this scan")
    job = manager.submit(FuncJob("dups", "Find duplicates", lambda j: duplicates.find_duplicates(sid, j), scan_id=sid))
    return job.to_dict()


def h_dups(q, body):
    sid = _scan(q)
    return duplicates.dup_groups(sid, _int(q, "offset", 0), min(200, _int(q, "limit", 50)), q.get("sort", "wasted"), q.get("q", ""))


def h_cleanup(q, body):
    ids = [int(x) for x in (q.get("scans") or "").split(",") if x.strip().isdigit()]
    if not ids:
        latest = store.latest_scans_by_root()
        drives = {d["root"].rstrip("\\").lower() for d in logical_drives()}
        ids = [s["id"] for k, s in latest.items() if k in drives] or [s["id"] for s in latest.values()]
    return cleanup.suggestions(ids)


def h_review(q, body):
    return {"items": cleanup.review(body.get("paths") or [])}


def h_delete(q, body):
    items = body.get("items") or []
    if not items:
        raise ApiError("Nothing selected")
    if not body.get("confirmed"):
        raise ApiError("Deletion must be confirmed in the review screen")
    mode = body.get("mode") or store.get_settings()["delete_mode"]
    return cleanup.delete_items(items, "permanent" if mode == "permanent" else "recycle", bool(body.get("acknowledged")))


def h_recycle_empty(q, body):
    if not body.get("confirmed"):
        raise ApiError("Must be confirmed")
    drive = str(body.get("drive") or "")
    if not re.fullmatch(r"[A-Za-z]:\\", drive):  # without a drive Windows would empty every Recycle Bin
        raise ApiError("Choose a drive")
    before = recycle_bin_info(drive)
    ok = empty_recycle_bin(drive)
    return {"ok": ok, "freed": before.get("size", 0) if ok else 0}


def h_compare_run(q, body):
    a, b = int(body["a"]), int(body["b"])
    if a == b:
        raise ApiError("Pick two different snapshots")
    sa, sb = store.get_scan(a), store.get_scan(b)
    if not sa or not sb:
        raise ApiError("That scan no longer exists", 404)
    if (sa["finished"] or 0) > (sb["finished"] or 0):
        a, b = b, a
    job = manager.submit(FuncJob("compare", "Compare snapshots", lambda j: history.compare(a, b, j), uses=(a, b)))
    return job.to_dict()


def h_compare(q, body):
    a, b = _int(q, "a"), _int(q, "b")
    row = store.catalog().execute("SELECT result FROM compares WHERE a=? AND b=?", (a, b)).fetchone()
    return json.loads(row[0]) if row else {"pending": True}


def h_trends(q, body):
    return history.trends(q.get("drive"), q.get("root"))


def h_settings(q, body):
    if body is not None:
        try:
            return store.set_settings(body)
        except ValueError as e:
            raise ApiError(str(e))
    return store.get_settings()


def h_action(q, body):
    act = body.get("action")
    path = body.get("path") or ""
    if act == "copy":
        return {"ok": copy_to_clipboard(body.get("text", ""))}
    if not path or not os.path.lexists(path):
        raise ApiError("That path no longer exists")
    if act == "open":
        open_path(path)
    elif act == "reveal":
        reveal_in_explorer(path)
    elif act == "properties":
        return {"ok": show_properties(path)}
    else:
        raise ApiError("Unknown action")
    return {"ok": True}


def h_browse(q, body):
    """List real folders on disk (for the scan-folder picker in browser mode)."""
    path = q.get("path") or ""
    if not path:
        return {"path": "", "items": [{"name": d["root"], "path": d["root"]} for d in logical_drives() if d["ready"]]}
    items = []
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False) and not e.is_junction():
                        items.append({"name": e.name, "path": e.path})
                except OSError:
                    pass
    except OSError as e:
        raise ApiError(e.strerror or str(e))
    items.sort(key=lambda x: x["name"].lower())
    return {"path": path, "parent": os.path.dirname(path.rstrip("\\")) if len(path.rstrip("\\")) > 2 else "", "items": items}


GET = {
    "/api/meta": h_meta, "/api/drives": h_drives, "/api/overview": lambda q, b: A.overview(), "/api/scans": h_scans,
    "/api/jobs": h_jobs, "/api/dir": h_dir, "/api/children": h_children, "/api/subdirs": h_subdirs,
    "/api/treemap": h_treemap, "/api/cats": h_cats, "/api/exts": h_exts, "/api/hist": h_hist, "/api/heavy": h_heavy,
    "/api/file": h_file, "/api/errors": h_errors, "/api/dups": h_dups, "/api/cleanup": h_cleanup,
    "/api/compare": h_compare, "/api/trends": h_trends, "/api/settings": h_settings, "/api/searchdirs": h_search_dirs,
    "/api/browse": h_browse,
}
POST = {
    "/api/scan": h_scan_start, "/api/rescan": h_rescan, "/api/scans/delete": h_scan_delete, "/api/job": h_job_action,
    "/api/search": h_search, "/api/dups/run": h_dups_run, "/api/review": h_review, "/api/delete": h_delete,
    "/api/recycle/empty": h_recycle_empty, "/api/compare": h_compare_run, "/api/settings": h_settings,
    "/api/action": h_action,
}


def _same(given, secret: str) -> bool:
    return secrets.compare_digest((given or "").encode("utf-8", "replace"), secret.encode())


class Handler(BaseHTTPRequestHandler):
    server_version = "DiskAtlas"
    protocol_version = "HTTP/1.1"
    timeout = 120  # drop connections that sit idle

    def log_message(self, *a):
        pass

    def _host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in ALLOWED_HOSTS

    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, default=str, separators=(",", ":")).encode("utf-8"))

    def _dispatch(self, table, body):
        url = urlparse(self.path)
        if not self._host_ok():
            return self._json(403, {"error": "Bad host"})
        if url.path.startswith("/api/"):
            if not _same(self.headers.get("X-DiskAtlas-Token"), TOKEN):
                return self._json(403, {"error": "Missing or wrong token - reload the page"})
            fn = table.get(url.path)
            if fn is None:
                return self._json(404, {"error": "Unknown endpoint"})
            q = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                return self._json(200, fn(q, body))
            except ApiError as e:
                return self._json(e.code, {"error": str(e)})
            except FileNotFoundError as e:
                return self._json(404, {"error": str(e)})
            except (KeyError, TypeError, ValueError) as e:
                traceback.print_exc()
                return self._json(400, {"error": f"Bad request ({type(e).__name__}: {e})"})
            except sqlite3.OperationalError as e:
                traceback.print_exc()
                return self._json(503, {"error": f"Database busy or damaged: {e}"})
            except Exception as e:
                traceback.print_exc()
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
            finally:
                store.release_connections()  # an open snapshot cannot be deleted
        if table is POST:
            return self._json(404, {"error": "Not found"})
        return self._static(url.path, parse_qs(url.query))

    def _static(self, path, q):
        if path in ("/", "/index.html"):
            if not _same((q.get("k") or [""])[-1], KEY):
                return self._send(403, b"<!doctype html><title>DiskAtlas</title><p>Open DiskAtlas from its shortcut. "
                                       b"This address only works with the key of the current session.",
                                  "text/html; charset=utf-8")
            with open(os.path.join(WEB, "index.html"), "rb") as fh:
                html = fh.read().replace(b"__TOKEN__", TOKEN.encode())
            csp = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                   "base-uri 'none'; form-action 'none'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            return self._send(200, html, "text/html; charset=utf-8", {"Content-Security-Policy": csp})
        # only files that are directly in web/ exist here; the requested text is never used as a path
        name = next((n for n in os.listdir(WEB) if "/" + n == path), None)
        full = os.path.join(WEB, name) if name else ""
        if not name or not os.path.isfile(full):
            return self._json(404, {"error": "Not found"})
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as fh:
            self._send(200, fh.read(), ctype)

    def do_GET(self):
        self._dispatch(GET, None)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > 20 * 1024 * 1024:
            self.close_connection = True  # the body is not read, so the connection cannot be reused
            return self._json(413, {"error": "Too large"})
        raw = self.rfile.read(n) if n else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self._json(400, {"error": "Bad JSON"})
        self._dispatch(POST, body)


def usage_sampler():
    while True:
        try:
            store.record_usage(logical_drives())
        except Exception:
            pass
        time.sleep(1800)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows "reuse address" lets a second program listen on the same port; ask for the opposite.
    allow_reuse_address = False

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/?k={KEY}"


def make_server(port: int, window=False) -> Server:
    """Raises instance.AlreadyRunning if DiskAtlas is open, OSError if the port is taken."""
    instance.acquire()
    try:
        srv = Server(("127.0.0.1", port), Handler)
    except OSError:
        instance.release()
        raise
    instance.publish(srv.url, window)
    store.ensure_dirs()
    store.catalog()
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("image/svg+xml", ".svg")
    # mark scans that were running when the app last closed
    for s in store.list_scans():
        if s["status"] == "running":
            store.update_scan(s["id"], status="failed", message="Interrupted (app closed during scan)")
        if s.get("dup_status") == "running":
            store.update_scan(s["id"], dup_status="cancelled")
    store.sweep_orphans()
    threading.Thread(target=usage_sampler, daemon=True).start()
    threading.Thread(target=lambda: detect_drives(True), daemon=True).start()  # warm the hardware cache
    return srv
