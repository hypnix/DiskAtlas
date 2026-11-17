"""Scan a real folder with DiskAtlas, then re-measure it with an independent walker and compare.

The independent walker uses os.listdir + os.lstat per entry (a different code path from the
scanner's scandir), skipping name-surrogate reparse points the same way.
Usage: python tests/validate_real.py <folder> [<folder> ...]
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DISKATLAS_DATA", tempfile.mkdtemp(prefix="diskatlas-validate-"))

from diskatlas import analytics as A, store  # noqa: E402
from diskatlas.jobs import ScanJob, manager  # noqa: E402


def independent(root):
    size = files = dirs = denied = 0
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            names = os.listdir("\\\\?\\" + d)
        except OSError:
            denied += 1
            continue
        for n in names:
            p = os.path.join(d, n)
            try:
                st = os.lstat("\\\\?\\" + p)
            except OSError:
                continue
            if st.st_file_attributes & 0x10:
                if st.st_file_attributes & 0x400 and st.st_reparse_tag & 0x20000000:
                    dirs += 1
                    continue
                dirs += 1
                stack.append(p)
            else:
                files += 1
                size += st.st_size
    return size, files, dirs, denied


for root in sys.argv[1:]:
    t0 = time.time()
    job = ScanJob(root)
    manager.submit(job)
    while job.status not in ("complete", "failed", "cancelled"):
        time.sleep(0.2)
    t_scan = time.time() - t0
    assert job.status == "complete", job.message
    s = store.get_scan(job.scan_id)
    t1 = time.time()
    size, files, dirs, denied = independent(root)
    t_ind = time.time() - t1
    info = A.dir_info(job.scan_id)
    print(f"{root}\n  DiskAtlas : {s['total_size']:>16,} bytes {s['files']:>10,} files {s['dirs'] - 1:>9,} folders  "
          f"{s['errors']} errors  {t_scan:.1f}s ({s['files'] / max(t_scan, .01):,.0f} files/s)")
    print(f"  Independent: {size:>16,} bytes {files:>10,} files {dirs:>9,} folders  {denied} unreadable  {t_ind:.1f}s")
    diff = s["total_size"] - size
    print(f"  Difference : {diff:,} bytes ({100 * diff / max(size, 1):.4f}%), {s['files'] - files:+,} files"
          + ("  (files changed while scanning are expected to differ slightly)" if diff else "  EXACT MATCH"))
