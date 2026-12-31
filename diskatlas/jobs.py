"""Background jobs: scans, duplicate hashing, snapshot comparisons, stats refresh.

One scan runs at a time (more are queued) so two scans never fight over the same disk.
Every job exposes a small progress dict that the UI polls about once a second.
"""
from __future__ import annotations

import itertools
import json
import os
import threading
import time
import traceback

from . import store
from .paths import plain
from .scanner import Cancelled, Progress, Scanner, build_indexes, cat_totals, compute_stats, subtree_rescan
from .winapi import logical_drives

_ids = itertools.count(1)


class Job:
    kind = "job"

    def __init__(self, title: str):
        self.id = next(_ids)
        self.title = title
        self.status = "queued"  # queued | running | paused | complete | cancelled | failed
        self.message = ""
        self.created = time.time()
        self.finished: float | None = None
        self.result = None
        self.scan_id: int | None = None
        self._cancel = False
        self._pause = threading.Event()
        self._pause.set()

    # subclasses override
    def run(self):
        raise NotImplementedError

    def progress(self) -> dict:
        return {}

    def pause(self):
        self._pause.clear()
        if self.status == "running":
            self.status = "paused"

    def resume(self):
        self._pause.set()
        if self.status == "paused":
            self.status = "running"

    def cancel(self):
        self._cancel = True
        self._pause.set()

    def checkpoint(self):
        if not self._pause.is_set():
            self._pause.wait()
        if self._cancel:
            raise Cancelled()

    def to_dict(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "status": self.status, "message": self.message,
                "created": self.created, "finished": self.finished, "scan_id": self.scan_id,
                "progress": self.progress(), "result": self.result if self.status == "complete" else None}


class ScanJob(Job):
    kind = "scan"

    def __init__(self, root: str, subtree_of: int | None = None, dir_id: int | None = None):
        root = os.path.abspath(plain(root))
        if len(root) == 2 and root[1] == ":":
            root += "\\"
        super().__init__(("Rescan " if dir_id else "Scan ") + root)
        self.root = root
        self.subtree_of = subtree_of
        self.dir_id = dir_id
        self.p = Progress()
        self.scanner: Scanner | None = None
        self._holder: list = []

    def pause(self):
        super().pause()
        sc = self.scanner or (self._holder[-1] if self._holder else None)
        if sc:
            sc.pause()
        self.p.paused = True

    def resume(self):
        super().resume()
        sc = self.scanner or (self._holder[-1] if self._holder else None)
        if sc:
            sc.resume()
        self.p.paused = False

    def cancel(self):
        super().cancel()
        sc = self.scanner or (self._holder[-1] if self._holder else None)
        if sc:
            sc.cancel()

    def progress(self) -> dict:
        return self.p.snapshot()

    def run(self):
        settings = store.get_settings()
        drive = None
        drive_root = os.path.splitdrive(self.root)[0] + "\\"
        for d in logical_drives():
            if d["root"].lower() == drive_root.lower():
                drive = d
        is_drive_root = len(self.root.rstrip("\\")) == 2
        if self.dir_id:
            base = store.get_scan(self.subtree_of)
            kind, root = "partial", base["root"]
        else:
            kind, root = "full", self.root
        sid = store.new_scan(root, kind=kind, base_scan=self.subtree_of, subtree=self.root if self.dir_id else None,
                             drive_total=drive["total"] if drive else None, drive_free=drive["free"] if drive else None)
        self.scan_id = sid
        path = store.scan_path(sid)
        con = store.create_scan_db(path)
        if is_drive_root and drive and not self.dir_id:
            self.p.expected_bytes = drive["used"]
        t0 = time.time()
        try:
            self.checkpoint()
            if self.dir_id:
                old_path = store.scan_path(self.subtree_of)
                old = store.scan_db(self.subtree_of)
                root_fr = subtree_rescan(old, con, old_path, self.dir_id, settings["scan_speed"], settings["background_io"],
                                         self.p, self._holder, self.checkpoint)
                if self._pause.is_set() is False and self._holder:
                    self._holder[-1].pause()
            else:
                con.executemany("INSERT INTO meta VALUES(?,?)", [("root", self.root), ("started", str(t0))])
                self.scanner = Scanner(con, self.root, speed=settings["scan_speed"], background=settings["background_io"],
                                       progress=self.p)
                if not self._pause.is_set():
                    self.scanner.pause()
                if self._cancel:
                    raise Cancelled()
                root_fr = self.scanner.run()
            self.p.phase = "indexing"
            self.p.current = "Building indexes"
            build_indexes(con)
            self.p.phase = "analysing"
            self.p.current = "Computing category and extension statistics"
            compute_stats(con)
            totals = con.execute("SELECT size, files, dirs FROM dirs WHERE id=(SELECT MIN(id) FROM dirs)").fetchone()
            nerr = con.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
            links = con.execute("SELECT COUNT(*) FROM dirs WHERE flags & 1").fetchone()[0]
            con.execute("INSERT OR REPLACE INTO meta VALUES('finished', ?)", (str(time.time()),))
            store.finalize_journal(con)
            con.commit()
            con.close()
            cats = cat_totals(store.scan_db(sid))
            store.update_scan(sid, status="complete", finished=time.time(), duration=time.time() - t0,
                              total_size=totals[0], files=totals[1], dirs=totals[2] + 1, errors=max(nerr, self.p.errors),
                              links=links, cats=json.dumps(cats), dup_status=None)
            self.result = {"scan_id": sid, "size": totals[0], "files": totals[1], "dirs": totals[2] + 1,
                           "errors": self.p.errors, "seconds": round(time.time() - t0, 1)}
            self.p.phase = "done"
            try:
                prune_old_scans(settings["keep_scans"])
            except Exception:  # tidying up must never turn a finished scan into a failed one
                traceback.print_exc()
        except Cancelled:
            con.close()
            store.delete_scan(sid)
            self.scan_id = None
            raise
        except Exception:
            try:
                con.close()
            except Exception:
                pass
            store.update_scan(sid, status="failed", finished=time.time(), message=traceback.format_exc()[-2000:])
            raise


def prune_old_scans(keep: int):
    """Keep the newest `keep` completed snapshots per root; older ones are removed."""
    by_root: dict[str, list] = {}
    for s in store.list_scans("complete"):
        by_root.setdefault(s["root"].lower(), []).append(s)
    for scans in by_root.values():
        for s in scans[max(1, int(keep)):]:
            if not manager.uses_scan(s["id"]):
                store.delete_scan(s["id"])
    for s in store.list_scans():
        if s["status"] in ("failed", "running") and not any(j.scan_id == s["id"] and j.status in ("running", "paused", "queued")
                                                           for j in manager.jobs.values()):
            if time.time() - (s["started"] or 0) > 60:
                store.delete_scan(s["id"])
    store.sweep_orphans()


class FuncJob(Job):
    """Generic job around a function(job) that updates self.prog."""

    def __init__(self, kind: str, title: str, fn, scan_id: int | None = None, uses: tuple = ()):
        super().__init__(title)
        self.kind = kind
        self.fn = fn
        self.scan_id = scan_id
        self.uses = uses
        self.prog: dict = {}

    def progress(self):
        return dict(self.prog)

    def run(self):
        self.result = self.fn(self)


class JobManager:
    def __init__(self):
        self.jobs: dict[int, Job] = {}
        self.lock = threading.Lock()
        self.scan_queue: list[ScanJob] = []
        self.scan_running: ScanJob | None = None

    def submit(self, job: Job) -> Job:
        with self.lock:
            self.jobs[job.id] = job
            if isinstance(job, ScanJob):
                self.scan_queue.append(job)
                self._kick()
            else:
                threading.Thread(target=self._run, args=(job,), daemon=True, name=f"job-{job.id}").start()
        return job

    def _kick(self):
        if self.scan_running is None and self.scan_queue:
            job = self.scan_queue.pop(0)
            self.scan_running = job
            threading.Thread(target=self._run, args=(job,), daemon=True, name=f"scan-{job.id}").start()

    def _run(self, job: Job):
        if job._cancel:
            job.status = "cancelled"
        else:
            job.status = "running" if job._pause.is_set() else "paused"
            try:
                job.run()
                job.status = "complete"
            except Cancelled:
                job.status = "cancelled"
                job.message = "Cancelled"
            except Exception as e:
                job.status = "failed"
                job.message = f"{type(e).__name__}: {e}"
                traceback.print_exc()
            finally:
                store.release_connections()
        job.finished = time.time()
        if isinstance(job, ScanJob):
            with self.lock:
                if self.scan_running is job:
                    self.scan_running = None
                self._kick()

    def get(self, job_id: int) -> Job | None:
        return self.jobs.get(job_id)

    def cancel(self, job_id: int):
        job = self.jobs.get(job_id)
        if not job:
            return
        with self.lock:
            if job in self.scan_queue:
                self.scan_queue.remove(job)
                job.status = "cancelled"
                job.finished = time.time()
                return
        job.cancel()

    def list(self) -> list[dict]:
        cutoff = time.time() - 3600
        return [j.to_dict() for j in sorted(self.jobs.values(), key=lambda j: -j.id)
                if j.status in ("queued", "running", "paused") or (j.finished or 0) > cutoff][:30]

    def uses_scan(self, scan_id: int) -> bool:
        """Is any unfinished job reading or writing this snapshot?"""
        return any(j.status in ("queued", "running", "paused")
                   and scan_id in (j.scan_id, getattr(j, "subtree_of", None), *getattr(j, "uses", ()))
                   for j in list(self.jobs.values()))

    def active_for_scan(self, scan_id: int, kind: str) -> Job | None:
        for j in list(self.jobs.values()):
            if j.scan_id == scan_id and j.kind == kind and j.status in ("queued", "running", "paused"):
                return j
        return None


manager = JobManager()
