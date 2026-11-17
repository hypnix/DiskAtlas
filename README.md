# DiskAtlas

A storage analyzer for Windows: real filesystem scanning, an SQLite index, treemap, file explorer,
duplicate finder, cleanup review and scan-to-scan history. Everything runs locally; nothing leaves the PC.

## Run it

- **Desktop window:** double-click `DiskAtlas.pyw` (uses pywebview, no console window).
- **In a browser:** double-click `Start DiskAtlas.bat`, or `python serve.py` → http://localhost:8830

Requires Python 3.12+ (uses `DirEntry.is_junction` and `st_birthtime`). `pywebview` is only needed for the window
version. No other dependencies.

## How it works

```
diskatlas/
  winapi.py      drives, volumes, disk health (one PowerShell query, cached), Recycle Bin, shell actions, clipboard
  scanner.py     Filesystem Scanner + Storage Indexer (os.scandir, batched SQLite writes, pause/cancel, throttling)
  categories.py  File Categorization Engine (folder hints + extensions)
  store.py       SQLite: data/catalog.db + one data/scans/scan_<id>.db per snapshot
  analytics.py   Storage Analytics Engine + Search Engine (all read queries)
  duplicates.py  Duplicate Detection Engine (size -> partial hash -> full BLAKE2b hash)
  history.py     Historical Comparison Engine (snapshot diffs, usage trends)
  cleanup.py     Cleanup Manager (suggestions, protection rules, deletion, index updates)
  jobs.py        background jobs (one scan at a time, queued), progress for the UI
  server.py      local HTTP API on 127.0.0.1 with a per-launch token
web/             frontend (vanilla JS, no build step): core.js, viz.js (treemap + charts), pages.js
```

**Scanning.** `os.scandir` gets size, dates and attributes straight from the directory listing, so no extra
system call per file. Rows go to SQLite in batches of 25,000. Only the current folder path is held in memory.
Folders get ids in depth-first order, and each one stores `last` (the highest id inside it), so "everything under
folder X" is a range query (`dir BETWEEN X.id AND X.last`). That makes per-folder breakdowns, folder-scoped
search and largest-files-in-a-folder fast at any size.

**Accuracy.**
- Junctions and symbolic links are recorded but never followed, so there are no loops and no double counting.
  OneDrive folders are cloud reparse points and are walked normally.
- Sparse, compressed and cloud files are counted at their real on-disk size (`GetCompressedFileSizeW`). The
  logical size is shown in the file details.
- Paths longer than 260 characters are read through `\\?\` paths.
- Folders Windows won't let you read are listed (Drive dashboard → Unreadable folders) and not guessed at.
- Validated on this PC: exact byte and file-count match with an independent walker on `C:\Program Files`
  (100.9 GB, 49,896 files) and `Documents`. A full `C:` scan (1.21 M files, 344 k folders) takes about 66 s and
  accounts for 97 % of the drive's used space. The rest is protected system areas and NTFS metadata.
- Known limit: hard links (mostly inside `C:\Windows\WinSxS`) are counted once per link, like Explorer does.

**Rescans.** Rescanning a folder writes a *new* snapshot. It copies everything outside that folder, scans the
folder fresh, then fixes the ancestors' totals. The previous snapshot stays browsable the whole time.

**Safety.** Nothing is ever deleted automatically. Every deletion goes through a review screen with an explicit
confirmation. The Recycle Bin is the default. The server refuses Windows folders, system-attribute files, drive
roots, profile roots, volume metadata and page/hibernation files no matter what the UI sends. Application data,
Program Files and hidden items need an extra acknowledgement. Temp items changed in the last day are not marked
low-risk.

**Security.** The API listens on 127.0.0.1 only, checks the `Host` header (blocks DNS rebinding) and requires a
random token embedded in the page. Other websites open in a browser therefore can't call it.

## Tests

```
python tests/test_engine.py                       # synthetic tree: sizes, ranges, junction loop, long paths,
                                                  # categories, search, duplicates, subtree rescan, compare, delete
python tests/validate_real.py "C:\Program Files"  # real folder vs independent walker
```

Data lives in `data/` (around 300 MB per snapshot of a 1.2 M-file drive; 5 snapshots kept per location by default).
