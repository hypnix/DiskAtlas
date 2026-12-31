"""Safety and security tests, one per bug found in the 1.0 audit. Run: python tests/test_safety.py

Rules for this file, so that a bug in the app cannot turn a test into an accident:
  - real system or user folders are only passed to read-only checks (protection, review, problem)
  - delete_items only ever gets paths inside BASE, a temporary folder made here
  - "Windows" in deletion tests is a fake folder inside BASE; the Recycle Bin is never emptied
"""
import gc
import json
import os
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
BASE = tempfile.mkdtemp(prefix="_tree-", dir=HERE)
os.environ["DISKATLAS_DATA"] = os.path.join(BASE, "appdata")

from diskatlas import analytics as A  # noqa: E402
from diskatlas import cleanup, duplicates, instance, paths, server, store, winapi  # noqa: E402
from diskatlas.jobs import FuncJob, ScanJob, manager  # noqa: E402

MB = 1_000_000


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def folder(name):
    return os.path.join(BASE, name)


def delete(path, mode="permanent", **extra):
    inside = paths.canon(path)
    assert inside.startswith(paths.canon(BASE) + "\\"), f"test bug: {path} is outside the test folder"
    return cleanup.delete_items([{"path": path, **extra}], mode, True)


def run(job, want="complete"):
    manager.submit(job)
    end = time.time() + 30
    while job.status not in ("complete", "failed", "cancelled") and time.time() < end:
        time.sleep(0.02)
    assert job.status == want, (job.status, job.message)
    return job


def find_dups(sid):
    return run(FuncJob("dups", "d", lambda j: duplicates.find_duplicates(sid, j), scan_id=sid)).result


def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", link, target], capture_output=True)
    assert paths.is_link(link)


def test_important_folders_are_protected():
    kf = winapi.known_folders()
    home = kf["home"]
    must = [kf[k] for k in ("home", "users", "desktop", "documents", "downloads", "pictures", "appdata", "localappdata",
                            "locallow", "program_files", "program_data", "windir", "temp")]
    must += [home + r"\AppData", kf["users"] + r"\Public", kf["users"] + r"\SomeoneElse", kf["users"] + r"\SomeoneElse\AppData\Local", "C:\\"]
    for p in must:
        assert cleanup.protection(p)[0] == "protected", p
        assert cleanup.protection(p.upper() + "\\")[0] == "protected", p
    for p in (home + r"\.ssh", home + r"\AppData\LocalLow\Game\save.dat", kf["users"] + r"\SomeoneElse\AppData\Roaming\App\x"):
        assert cleanup.protection(p)[0] == "caution", p
    assert cleanup.protection(kf["documents"] + r"\old notes.txt")[0] == "ok"
    assert cleanup.protection(kf["temp"] + r"\abc.tmp")[0] == "ok"


def test_other_spellings_are_recognised():
    win = winapi.known_folders()["windir"]
    letter, rest = win[0], win[2:]
    for p in (rf"\\?\{win}\System32", rf"\\.\{win}\System32", rf"\\localhost\{letter}${rest}\System32",
              rf"\\?\UNC\localhost\{letter}${rest}\System32", win + r".\System32"):
        assert cleanup.protection(p)[0] == "protected", p
    if os.path.exists(r"C:\PROGRA~1"):
        assert cleanup.protection(r"C:\PROGRA~1")[0] == "protected"
        assert cleanup.protection(r"C:\PROGRA~1\Common Files")[0] == "caution"
    for p in ("relative.txt", r"C:\a\..\b", "C:/a/b", "", None, r"C:nope", "C:\\bad\ufffdname"):
        assert paths.problem(p), p
        assert cleanup.review([p])[0]["level"] == "protected", p


def test_fake_windows_folder_cannot_be_deleted():
    victim = write(folder(r"fakewin\System32\kernel.dll"))
    fake = folder("fakewin")
    link = folder("innocent")
    real = cleanup.known_folders
    cleanup.known_folders = lambda: dict(real(), windir=fake)
    try:
        junction(link, fake)
        unc = f"\\\\localhost\\{victim[0]}$" + victim[2:]
        for p in (victim, os.path.dirname(victim), fake, paths.long(victim), unc, link + r"\System32\kernel.dll"):
            out = cleanup.delete_items([{"path": p}], "permanent", True) if p != fake else delete(p)
            assert out["ok"] == 0 and "Refused" in out["results"][0]["msg"], (p, out)
            assert os.path.exists(victim), p
        assert delete(BASE + r"\FAKEWIN.\System32")["ok"] == 0 and os.path.exists(victim)  # taken literally: no such folder
    finally:
        cleanup.known_folders = real
    os.rmdir(link)


def test_link_deletion_leaves_target():
    real = write(folder(r"real\keep.txt"))
    link = folder("link")
    junction(link, os.path.dirname(real))
    assert delete(link, "recycle")["ok"] == 0
    out = delete(link)
    assert out["ok"] == 1 and out["freed"] == 0 and os.path.exists(real) and not os.path.lexists(link), out
    # a folder that contains a link: the link goes, its target stays
    os.makedirs(folder("holder"))
    junction(folder(r"holder\link"), os.path.dirname(real))
    assert delete(folder("holder"))["ok"] == 1 and os.path.exists(real)


def test_recycle_never_erases():
    f = write(folder(r"net\x.txt"), b"hello")
    unc = f"\\\\localhost\\{f[0]}$" + f[2:]
    for p in (unc, "\\\\?\\UNC" + unc[1:]):
        out = cleanup.delete_items([{"path": p}], "recycle", True)
        assert out["ok"] == 0 and os.path.exists(f), out
    root = os.path.splitdrive(f)[0] + "\\"
    cap = winapi._bin_capacity(root, winapi._space(root)[0])
    assert winapi.recycle_problem(f, cap + 1, len(f)), "larger than the bin"
    assert winapi.recycle_problem(f, 5, 300), "too long for the bin"
    if cap:
        used = winapi.recycle_bin_info(root)["size"]
        assert (winapi.recycle_problem(f, 5, len(f)) is None) == (used + 5 <= cap)


def test_duplicates_keep_a_good_copy():
    r = folder("dup")
    a, b, c = r + r"\a.bin", r + r"\b.bin", r + r"\c.bin"
    for p in (a, b, c):
        write(p, b"Z" * 2 * MB)
    sid = run(ScanJob(r)).scan_id
    assert find_dups(sid)["wasted"] == 4 * MB
    out = cleanup.delete_items([{"path": a, "keep": b, "scan_id": sid}, {"path": b, "keep": a, "scan_id": sid}], "permanent", True)
    assert out["ok"] == 0 and os.path.exists(a) and os.path.exists(b), "both copies chosen"
    assert delete(a, keep=b, scan_id=sid)["ok"] == 1 and os.path.exists(b)
    assert store.get_scan(sid)["dup_summary"]["wasted"] == 2 * MB  # totals follow the deletion
    st = os.stat(b)
    write(b, b"CHANGED")
    assert delete(c, keep=b, scan_id=sid)["ok"] == 0 and os.path.exists(c), "kept copy changed size"
    write(b, b"Y" * 2 * MB)
    os.utime(b, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert delete(c, keep=b, scan_id=sid)["ok"] == 0 and os.path.exists(c), "changed, same size and date"
    os.remove(b)
    assert delete(c, keep=b, scan_id=sid)["ok"] == 0 and os.path.exists(c), "kept copy is gone"


def test_hard_links_are_not_recoverable():
    r = folder("hl")
    a = write(r + r"\a.bin", b"H" * 2 * MB)
    os.link(a, r + r"\a2.bin")
    sid = run(ScanJob(r)).scan_id
    assert find_dups(sid)["groups"] == 0
    write(r + r"\b.bin", b"H" * 2 * MB)
    sid = run(ScanJob(r)).scan_id
    assert find_dups(sid)["wasted"] == 2 * MB
    assert delete(r + r"\a2.bin")["freed"] == 0
    os.link(a, r + r"\a3.bin")
    assert delete(r)["freed"] == 4 * MB  # each file once


def test_sparse_read_only_and_long_paths():
    sp = write(folder("s.img"), b"")
    subprocess.run(["fsutil", "sparse", "setflag", sp], capture_output=True)
    with open(sp, "r+b") as fh:
        fh.truncate(1024 ** 3)
    assert delete(sp)["freed"] < 100 * MB
    ro = write(folder(r"ro\a.txt"))
    os.chmod(ro, stat.S_IREAD)
    assert delete(os.path.dirname(ro))["ok"] == 1
    r = folder("long")
    deep = r + "\\" + "\\".join("d" * 40 for _ in range(7))
    os.makedirs(paths.long(deep))
    f = deep + "\\f.bin"
    with open(paths.long(f), "wb") as fh:
        fh.write(b"1" * 500)
    sid = run(ScanJob(r)).scan_id
    assert delete(f, "recycle", scan_id=sid)["ok"] == 0 and not paths.gone(f)
    assert store.get_scan(sid)["files"] == 1
    assert delete(f, scan_id=sid)["ok"] == 1 and paths.gone(f)
    assert store.get_scan(sid)["files"] == 0


def test_invalid_file_name_does_not_stop_a_scan():
    r = folder("sur")
    write(r + "\\ok.txt")
    write(r + "\\bad\ud800dir\\x\udc00.txt")
    sid = run(ScanJob(r)).scan_id
    assert store.get_scan(sid)["files"] == 2
    json.dumps(A.search(sid, {}))


def test_cleanup_labels_and_totals():
    r = folder(r"u\Downloads")
    old = time.time() - 400 * 86400
    exe = write(r + r"\MyTool_setup.exe", b"x" * 2 * MB)
    os.utime(exe, (old, old))
    sid = run(ScanJob(folder("u"))).scan_id
    groups = {g["key"]: g for g in cleanup.suggestions([sid])["groups"]}
    assert [i["safety"] for i in groups["installers"]["items"]] == ["review"], groups["installers"]

    def item(p, n):
        return {"path": p, "kind": "file", "recoverable": n}
    assert cleanup._union([item(r"C:\t", 10), item(r"C:\t\a", 4), item(r"C:\T", 10), item(r"C:\u", 1)]) == 11


def test_settings_snapshots_and_failures():
    for bad in ({"keep_scans": "abc"}, {"scan_speed": "warp"}, {"background_io": 3}, {"unused_days": -1}, {"keep_scans": True}):
        try:
            store.set_settings(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    store.catalog().execute("INSERT OR REPLACE INTO settings VALUES('keep_scans', '\"abc\"')")
    store.catalog().commit()
    assert store.get_settings()["keep_scans"] == 5
    r = folder("snap")
    for n in ("1", "2"):
        write(r + f"\\{n}.bin", b"S" * 2 * MB)
    sid = run(ScanJob(r)).scan_id
    assert store.scan_db(sid) is store.scan_db(sid)
    real, duplicates._full_hash = duplicates._full_hash, lambda *a: 1 / 0
    try:
        run(FuncJob("dups", "d", lambda j: duplicates.find_duplicates(sid, j), scan_id=sid), want="failed")
    finally:
        duplicates._full_hash = real
    assert store.get_scan(sid)["dup_status"] == "failed"
    # a snapshot that is open elsewhere is cleaned up later
    store.release_connections()
    hold = sqlite3.connect(store.scan_path(sid))
    hold.execute("SELECT COUNT(*) FROM files").fetchone()
    store.delete_scan(sid)
    hold.close()
    store.sweep_orphans()
    assert not os.path.exists(store.scan_path(sid))


def test_old_scans_move_to_the_new_folder():
    code = """import os, sys
sys.path.insert(0, sys.argv[1]); os.environ.pop('DISKATLAS_DATA', None)
os.environ['LOCALAPPDATA'] = sys.argv[2]
from diskatlas import store
store.OLD_DATA_DIR = sys.argv[3]
store.move_old_data()
print(store.DATA_DIR)"""

    def move(local, old):
        res = subprocess.run([sys.executable, "-c", code, os.path.dirname(HERE), local, old], capture_output=True, text=True, timeout=30)
        assert res.returncode == 0, res.stderr
        return res.stdout.strip()

    local, old = folder("Local"), folder(r"program\data")
    new = local + r"\DiskAtlas"
    assert move(local, old) == new and not os.path.exists(new)  # nothing to move
    write(old + r"\catalog.db", b"cat")
    write(old + r"\scans\scan_1.db", b"scan")
    with open(old + r"\scans\scan_1.db", "rb"):  # still in use: stay with the old folder, complete
        assert move(local, old) == old and os.path.exists(old + r"\catalog.db")
    os.makedirs(new, exist_ok=True)
    assert move(local, old) == new and not os.path.exists(old)
    with open(new + r"\scans\scan_1.db", "rb") as fh:
        assert fh.read() == b"scan"
    write(old + r"\catalog.db", b"other")  # never overwrites scans that are already there
    assert move(local, old) == new
    with open(new + r"\catalog.db", "rb") as fh:
        assert fh.read() == b"cat"


def test_background_priority_works():
    ok = []
    t = threading.Thread(target=lambda: ok.extend([winapi.set_background_priority(True), winapi.set_background_priority(False)]))
    t.start()
    t.join()
    assert ok == [True, True]


def test_server_is_closed_to_others():
    secret = write(folder("secret.txt"), b"CANARY")
    emptied = []
    server.empty_recycle_bin = lambda drive=None: emptied.append(drive)  # never the real thing
    server.usage_sampler = lambda: None  # would keep the test database open
    srv = server.make_server(0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def req(path, method="GET", body=b"", **headers):
        head = {"Host": "localhost", "Connection": "close", "Content-Length": str(len(body)), **{k.replace("_", "-"): v for k, v in headers.items()}}
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            s.settimeout(5)
            s.sendall(f"{method} {path} HTTP/1.1\r\n".encode() + "".join(f"{k}: {v}\r\n" for k, v in head.items()).encode("latin-1") + b"\r\n" + body)
            out = b""
            while chunk := s.recv(65536):
                out += chunk
        return int(out.split(b" ")[1]), out

    tail = secret[3:]
    for p in ("\\" + tail.replace("\\", "/"), f"/\\\\localhost\\{secret[0]}$\\{tail}", "/../README.md", "/..\\README.md", "/" + secret, "/sub/app.css"):
        code, out = req(p)
        assert code == 404 and b"CANARY" not in out, (p, code)
    code, out = req("/")
    assert code == 403 and server.TOKEN.encode() not in out
    assert req("/?k=wrong")[0] == 403
    code, out = req("/?k=" + server.KEY)
    assert code == 200 and server.TOKEN.encode() in out
    assert req("/app.css")[0] == 200 and req("/core.js")[0] == 200
    assert req("/api/scans")[0] == 403
    assert req("/api/scans", X_DiskAtlas_Token="\xe9")[0] == 403
    tok = {"X_DiskAtlas_Token": server.TOKEN}
    assert req("/api/scans", **tok)[0] == 200
    assert req("/api/scans", **{**tok, "Host": "evil.example"})[0] == 403
    assert req("/api/recycle/empty", "POST", b'{"confirmed": true}', **tok)[0] == 400 and not emptied
    assert req("/api/scan", "POST", b"[]", **tok)[0] == 400
    assert req("/api/scans/delete", "POST", b"{}", **tok)[0] == 400
    assert req("/api/settings", "POST", b'{"keep_scans": "abc"}', **tok)[0] == 400
    assert req("/api/delete", "POST", json.dumps({"items": [{"path": secret}]}).encode(), **tok)[0] == 400  # not confirmed
    assert os.path.exists(secret)
    # nobody else can listen on the same port
    with socket.socket() as other:
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            other.bind(("127.0.0.1", port))
        except OSError:
            pass
        else:
            raise AssertionError("port shared")
    # a second launch finds the first one and leaves its running scan alone
    sid = store.new_scan("X:\\")
    code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom diskatlas import instance, server\n"
            "try: server.make_server(0); print('started')\nexcept instance.AlreadyRunning as e: print(e.url, e.pid)")
    res = subprocess.run([sys.executable, "-c", code, os.path.dirname(HERE)], capture_output=True, text=True, timeout=30)
    assert res.stdout.split() == [srv.url, str(os.getpid())], res
    assert store.get_scan(sid)["status"] == "running"
    store.delete_scan(sid)
    srv.shutdown()
    srv.server_close()


if __name__ == "__main__":
    failed = 0
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                try:
                    fn()
                    print("ok  ", name)
                except Exception:
                    failed += 1
                    print("FAIL", name)
                    traceback.print_exc()
    finally:
        store.release_connections()
        store.catalog().close()
        instance.release()
        gc.collect()  # databases of finished jobs may still be held by a traceback
        for _ in range(20):  # request threads may still be closing their databases
            shutil.rmtree(paths.long(BASE), ignore_errors=True)  # does not follow junctions
            if not os.path.exists(BASE):
                break
            time.sleep(0.1)
    print("ALL SAFETY TESTS PASSED" if not failed else f"{failed} FAILED")
    sys.exit(bool(failed))
