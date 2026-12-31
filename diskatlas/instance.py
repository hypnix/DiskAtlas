"""One running DiskAtlas per data folder, and the private address of the one that is running.

The page can only be opened with a random key that changes on every launch. The key is kept in a folder that
only this Windows user can read, so a second launch can find the running app but other accounts cannot.
"""
from __future__ import annotations

import json
import msvcrt
import os

from . import store

_lock = None


class AlreadyRunning(Exception):
    def __init__(self, session: dict):
        super().__init__("DiskAtlas is already running")
        self.url = session.get("url")
        self.pid = session.get("pid")
        self.window = bool(session.get("window"))  # it has its own window (not a browser page)


def _session_file() -> str:
    folder = os.path.join(store.DATA_DIR, "session")
    try:
        os.mkdir(folder, 0o700)  # on Windows: this user, administrators and the system only
    except FileExistsError:
        pass
    return os.path.join(folder, "session.json")


def acquire():
    """Take the lock, or raise AlreadyRunning. Windows drops the lock by itself when the process ends."""
    global _lock
    if _lock is not None:
        return
    store.move_old_data()
    store.ensure_dirs()
    fh = open(os.path.join(store.DATA_DIR, "app.lock"), "a+b")
    try:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        try:
            with open(_session_file(), encoding="utf-8") as sf:
                session = json.load(sf)
        except (OSError, ValueError):
            session = {}
        raise AlreadyRunning(session) from None
    _lock = fh


def release():
    global _lock
    if _lock is not None:
        _lock.close()
        _lock = None


def publish(url: str, window=False):
    with open(_session_file(), "w", encoding="utf-8") as fh:
        json.dump({"url": url, "pid": os.getpid(), "window": window}, fh)
