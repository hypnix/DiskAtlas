# DiskAtlas

A storage analyzer for Windows: real filesystem scanning, an SQLite index, treemap, file explorer,
duplicate finder, cleanup review and scan-to-scan history. Everything runs locally; nothing leaves the PC.

## Install

Download **[DiskAtlas-Setup.exe](https://github.com/hypnix/DiskAtlas/releases/latest/download/DiskAtlas-Setup.exe)** and
run it. Python is not needed. It installs for your Windows account only (no administrator prompt) and adds a Start menu
entry and an uninstaller. For 64-bit Windows 10 and 11.

The installer is not code-signed, so Windows may show "Windows protected your PC". Choose **More info → Run anyway**
if you trust it, or run from source as below. The SHA-256 of each installer is in its release notes.

To update, run the newer installer. Your scans and settings are kept.

## Run from source

Requires Python 3.12+.

- **Desktop window:** `pip install -r requirements.txt` once, then double-click `DiskAtlas.pyw`.
- **In a browser:** double-click `Start DiskAtlas.bat`, or `python serve.py` (no packages needed). The address contains
  a key that changes on every launch, so open it through the app, not from a bookmark.
- **Build the installer:** `python installer/build_setup.py` (needs [Inno Setup 6](https://jrsoftware.org/isinfo.php)).

## How it works

```
diskatlas/
  winapi.py      drives, volumes, disk health (one PowerShell query, cached), Recycle Bin, shell actions, clipboard
  paths.py       path spellings, links and file identity (used by every safety check)
  instance.py    one running app per data folder, and its private address
  scanner.py     Filesystem Scanner + Storage Indexer (os.scandir, batched SQLite writes, pause/cancel, throttling)
  categories.py  File Categorization Engine (folder hints + extensions)
  store.py       SQLite: catalog.db + one scans/scan_<id>.db per snapshot
  analytics.py   Storage Analytics Engine + Search Engine (all read queries)
  duplicates.py  Duplicate Detection Engine (size -> partial hash -> full BLAKE2b hash)
  history.py     Historical Comparison Engine (snapshot diffs, usage trends)
  cleanup.py     Cleanup Manager (suggestions, protection rules, deletion, index updates)
  jobs.py        background jobs (one scan at a time, queued), progress for the UI
  server.py      local HTTP API on 127.0.0.1 with a per-launch token
installer/       builds DiskAtlas-Setup.exe (PyInstaller + Inno Setup)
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

**Do I have to scan every time?** No. Every scan is saved, and the app opens on the latest one. Scan again only when
you want current numbers; rescanning a single folder is much quicker than a whole drive.

**Safety.** Nothing is ever deleted automatically. Every deletion goes through a review screen with an explicit
confirmation, and the Recycle Bin is the default.
- Always refused: Windows, system files, drive roots, volume metadata, user profiles, the real Desktop, Documents
  and similar folders (also when they were moved, for example into OneDrive), and every folder that contains one of those.
  The check resolves short names, junctions, network and `\\?\` spellings, and compares file identities.
- Extra acknowledgement needed: application data, Program Files, settings folders such as `.ssh`, hidden items.
- Windows erases files for good when they do not fit in the Recycle Bin or the drive has none. DiskAtlas refuses in
  that case and says so, instead of claiming it was recycled.
- A duplicate is only deleted while the copy you keep still exists and neither copy has changed since the comparison
  (size, date, and first and last 64 KB).
- Hard links are one file with several names: they are not listed as recoverable space.

This is an early version. Keep a backup of anything you cannot lose.

**Security.** The API listens on 127.0.0.1 only, on a port no other program can share. The page opens only with a random
per-launch key, stored where just your Windows account, administrators and the system can read it. API calls also need a
token from that page and a local `Host` header (blocks DNS rebinding). Programs already running under your own account
are not kept out; they could delete your files without DiskAtlas.

## Tests

```
python tests/test_engine.py                       # synthetic tree: sizes, ranges, junction loop, long paths,
                                                  # categories, search, duplicates, subtree rescan, compare, delete
python tests/test_safety.py                       # protected folders, path tricks, Recycle Bin, duplicates, links,
                                                  # local access, double launch (deletes only its own files)
python tests/validate_real.py "C:\Program Files"  # real folder vs independent walker
```

Data lives in `%LOCALAPPDATA%\DiskAtlas`, or the folder in `DISKATLAS_DATA` (around 300 MB per snapshot of a 1.2 M-file drive; 5 snapshots kept per location by default).

## License

MIT, see [LICENSE](LICENSE).
