"""Engine tests on a synthetic tree with known sizes. Run: python -m pytest tests -q  (or python tests/test_engine.py)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
DATA = tempfile.mkdtemp(prefix="diskatlas-test-data-")
os.environ["DISKATLAS_DATA"] = DATA

from diskatlas import analytics as A  # noqa: E402
from diskatlas import categories as C  # noqa: E402
from diskatlas import cleanup, duplicates, history, store  # noqa: E402
from diskatlas.jobs import FuncJob, ScanJob, manager  # noqa: E402


def write(path, size, fill=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write((fill * (size // len(fill) + 1))[:size])


def make_tree(root):
    expected = {}

    def w(rel, size, fill=b"x"):
        write(os.path.join(root, rel), size, fill)
        expected[rel] = size

    w("docs/report.pdf", 120_000)
    w("docs/notes.txt", 1_500)
    w("photos/a.jpg", 2_000_000, b"A")
    w("photos/copy/a.jpg", 2_000_000, b"A")          # duplicate of a.jpg
    w("photos/b.jpg", 2_000_000, b"B")               # same size, different content
    w("videos/clip.mp4", 5_000_000)
    w("steamapps/common/Game/data.pak", 3_000_000)    # Games via folder hint
    w("steamapps/common/Game/intro.mp4", 1_000_000)   # Games, not Videos
    w("proj/node_modules/lib/index.js", 40_000)       # Development
    w("proj/main.py", 2_000)
    w("deep/" + "/".join(f"level{i:02d}_abcdefghijklmnop" for i in range(14)) + "/deep.bin", 777)  # > 260 chars
    w("Downloads/setup_tool.exe", 1_200_000)
    w("noext", 10)
    os.makedirs(os.path.join(root, "empty/inner"), exist_ok=True)
    # junction pointing back up: must be recorded but not followed (no loop, no double count)
    subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(root, "photos", "loop"), root], capture_output=True)
    return expected


def run_job(job):
    manager.submit(job)
    for _ in range(600):
        if job.status in ("complete", "failed", "cancelled"):
            break
        time.sleep(0.05)
    assert job.status == "complete", (job.status, job.message)
    return job


def test_all():
    root = tempfile.mkdtemp(prefix="_tree-", dir=HERE)
    try:
        expected = make_tree(root)
        total = sum(expected.values())
        job = run_job(ScanJob(root))
        sid = job.scan_id
        scan = store.get_scan(sid)
        assert scan["status"] == "complete"
        assert scan["total_size"] == total, (scan["total_size"], total)
        assert scan["files"] == len(expected), (scan["files"], len(expected))
        assert scan["links"] == 1

        info = A.dir_info(sid)
        assert info["size"] == total
        photos = A.dir_info(sid, path=os.path.join(root, "photos"))
        assert photos["size"] == 6_000_000, photos["size"]
        # depth-first id range covers exactly the subtree
        con = store.scan_db(sid)
        n = con.execute("SELECT COUNT(*), SUM(size) FROM files WHERE dir BETWEEN ? AND ?", (photos["id"], photos["last"])).fetchone()
        assert tuple(n) == (3, 6_000_000)
        # every folder size equals the sum of its files in range
        for r in con.execute("SELECT id, last, size, files FROM dirs"):
            s = con.execute("SELECT COALESCE(SUM(size),0), COUNT(*) FROM files WHERE dir BETWEEN ? AND ?", (r[0], r[1])).fetchone()
            assert (s[0], s[1]) == (r[2], r[3]), r

        # long path was reached
        assert con.execute("SELECT COUNT(*) FROM files WHERE name='deep.bin'").fetchone()[0] == 1

        # categories
        cats = {c["name"]: c for c in A.cat_stats(sid)}
        assert cats["Games"]["size"] == 4_000_000
        assert cats["Videos"]["size"] == 5_000_000
        assert cats["Images"]["size"] == 6_000_000
        assert cats["Development"]["size"] == 42_000
        assert cats["Installers"]["size"] == 1_200_000
        assert cats["Documents"]["size"] == 121_500
        assert cats["Uncategorized"]["files"] == 1
        assert sum(c["size"] for c in cats.values()) == total

        # extensions
        exts = {e["ext"]: e for e in A.ext_stats(sid)}
        assert exts[".jpg"]["files"] == 3 and exts[".jpg"]["size"] == 6_000_000
        assert exts[".mp4"]["files"] == 2

        # search & filters
        r = A.search(sid, {"min_size": 1_500_000})
        assert r["total"] == 5, r["total"]
        r = A.search(sid, {"ext": "jpg", "name": "a"})
        assert r["total"] == 2
        r = A.search(sid, {"dir_path": os.path.join(root, "steamapps")})
        assert r["total"] == 2
        r = A.search(sid, {"name": "*.mp4"})
        assert r["total"] == 2
        assert A.search(sid, {}, sort="size")["items"][0]["name"] == "clip.mp4"

        # explorer listing: folders and files mixed, sorted by size
        top = A.children(sid, info["id"])
        assert top["items"][0]["name"] == "photos"
        assert top["total"] == len(os.listdir(root))

        # treemap sums
        tm = A.treemap(sid, info["id"], depth=2)
        assert sum(c["size"] for c in tm["children"]) == total

        # duplicates: only the real copy pair, not b.jpg
        dj = run_job(FuncJob("dups", "dups", lambda j: duplicates.find_duplicates(sid, j), scan_id=sid))
        assert dj.result["groups"] == 1 and dj.result["wasted"] == 2_000_000, dj.result
        groups = duplicates.dup_groups(sid)["groups"]
        assert {os.path.basename(os.path.dirname(f["path"])) for f in groups[0]["files"]} == {"photos", "copy"}

        # cleanup suggestions + protection rules
        assert cleanup.protection(os.environ.get("WINDIR", r"C:\Windows") + r"\System32\kernel32.dll")[0] == "protected"
        assert cleanup.protection("C:\\")[0] == "protected"
        assert cleanup.protection(os.path.expanduser("~"))[0] == "protected"
        assert cleanup.protection(os.path.join(os.environ["APPDATA"], "SomeApp", "settings.json"))[0] == "caution"
        sug = cleanup.suggestions([sid])
        keys = {g["key"]: g for g in sug["groups"]}
        assert keys["duplicates"]["total"] == 2_000_000
        assert any(i["path"].endswith("inner") or i["path"].endswith("empty") for i in keys["empty"]["items"])

        # subtree rescan: add a file under photos, rescan just that folder
        write(os.path.join(root, "photos", "new.png"), 333_333)
        rj = run_job(ScanJob(os.path.join(root, "photos"), subtree_of=sid, dir_id=photos["id"]))
        sid2 = rj.scan_id
        s2 = store.get_scan(sid2)
        assert s2["total_size"] == total + 333_333, (s2["total_size"], total + 333_333)
        con2 = store.scan_db(sid2)
        for r in con2.execute("SELECT id, last, size, files FROM dirs"):
            s = con2.execute("SELECT COALESCE(SUM(size),0), COUNT(*) FROM files WHERE dir BETWEEN ? AND ?", (r[0], r[1])).fetchone()
            assert (s[0], s[1]) == (r[2], r[3]), ("after subtree rescan", r, tuple(s))
        # parent pointers valid
        bad = con2.execute("SELECT COUNT(*) FROM dirs d WHERE d.parent != 0 AND NOT EXISTS (SELECT 1 FROM dirs p WHERE p.id=d.parent)").fetchone()[0]
        assert bad == 0

        # compare snapshots
        cmpj = run_job(FuncJob("compare", "c", lambda j: history.compare(sid, sid2, j)))
        res = cmpj.result
        assert res["new"]["count"] == 1 and res["new"]["size"] == 333_333, res["new"]
        assert res["deleted"]["count"] == 0
        spec = [g for g in res["grown"] if g["specific"]]
        assert spec[0]["path"].endswith("photos"), spec

        # deletion: recycle a file, verify index update; refuse protected
        target = os.path.join(root, "docs", "notes.txt")
        out = cleanup.delete_items([{"path": target, "scan_id": sid2}], "permanent", False)
        assert out["ok"] == 1 and not os.path.exists(target)
        assert store.get_scan(sid2)["total_size"] == total + 333_333 - 1_500
        # real system files only ever go through the read-only check, never through delete_items
        assert cleanup.review([os.environ.get("WINDIR", r"C:\Windows") + r"\notepad.exe"])[0]["level"] == "protected"
        # folder delete through the Recycle Bin path
        out = cleanup.delete_items([{"path": os.path.join(root, "empty"), "scan_id": sid2}], "recycle", False)
        assert out["ok"] == 1, out
        con2 = store.scan_db(sid2)
        assert con2.execute("SELECT COUNT(*) FROM dirs WHERE name='empty'").fetchone()[0] == 0
        print("ALL ENGINE TESTS PASSED")
    finally:
        j = os.path.join(root, "photos", "loop")
        if os.path.lexists(j):
            os.rmdir(j)  # removes the junction only, never its target
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    test_all()
