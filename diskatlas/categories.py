"""File Categorization Engine.

A file's category comes from two signals:
  1. a *folder hint* inherited down the tree (inside a Steam library -> Games, inside C:\\Windows -> System, ...)
  2. its extension (and, for installers, its name).
Folder hints win over extensions so a game's .mp4 cutscenes count as Games, not Videos.
"""
from __future__ import annotations

CATEGORIES = [
    "Applications", "Games", "Documents", "Images", "Videos", "Audio", "Archives", "Installers",
    "Development", "System", "Temporary", "Backups", "Other", "Uncategorized",
]
(APPS, GAMES, DOCS, IMAGES, VIDEOS, AUDIO, ARCHIVES, INSTALLERS, DEV, SYSTEM, TEMP, BACKUPS, OTHER, UNCAT) = range(14)
NCAT = len(CATEGORIES)

COLORS = [
    "#4C8DFF", "#A970FF", "#E8C547", "#3FBF8F", "#F0655B", "#F59E42", "#C9784A", "#E36FB4",
    "#47C1D9", "#7D8796", "#9AAB4A", "#5E6CD8", "#5B6575", "#3D4452",
]

DESCRIPTIONS = {
    APPS: "Programs and their resources (Program Files, AppData\\Local\\Programs, .exe/.dll)",
    GAMES: "Game libraries: Steam, Epic, GOG, Xbox, Riot, EA, Ubisoft, Battle.net and similar",
    DOCS: "Office documents, PDFs, text, e-books, spreadsheets, presentations",
    IMAGES: "Photos, screenshots, artwork, design files",
    VIDEOS: "Movies, recordings, clips, project renders",
    AUDIO: "Music, podcasts, recordings, samples",
    ARCHIVES: "Compressed archives and disk images (.zip, .7z, .rar, .iso)",
    INSTALLERS: "Setup programs and packages (.msi, .msix, setup*.exe, installer caches)",
    DEV: "Source code, repositories, node_modules, virtual environments, SDK caches",
    SYSTEM: "Windows itself, page/hibernation files, recovery and volume metadata",
    TEMP: "Temporary files, caches, crash dumps, Recycle Bin contents",
    BACKUPS: "Backup copies (.bak/.old), File History, Windows.old",
    OTHER: "Recognised data files that are not in any category above (databases, logs, configs, game assets)",
    UNCAT: "Files with unknown or no extension that could not be classified confidently",
}

_EXT = {}


def _add(cat, exts):
    for e in exts.split():
        _EXT["." + e] = cat


_add(APPS, "exe dll com scr ocx cpl msc appx-app lnkapp jar apk ax efi drv")
_add(DOCS, "pdf doc docx docm dot dotx odt rtf txt md markdown xls xlsx xlsm xlsb ods csv tsv ppt pptx pptm odp key pages "
           "numbers epub mobi azw azw3 djvu xps oxps one onepkg pub vsd vsdx tex wpd wps msg eml mbox ics vcf")
_add(IMAGES, "jpg jpeg jpe jfif png gif bmp tif tiff webp heic heif avif raw cr2 cr3 nef arw dng orf rw2 raf psd psb "
             "ai xcf kra clip svg eps ico icns tga dds exr hdr jxl")
_add(VIDEOS, "mp4 m4v mkv mov avi wmv flv webm mpg mpeg m2ts mts ts vob 3gp ogv rmvb prproj aep veg drp braw r3d mxf")
_add(AUDIO, "mp3 wav flac aac m4a ogg oga opus wma aiff aif alac mid midi amr ape wv dsf als flp ptx sesx")
_add(ARCHIVES, "zip 7z rar tar gz tgz bz2 tbz2 xz txz zst lz lzma cab arj iso img dmg wim esd vhd vhdx vmdk zipx")
_add(INSTALLERS, "msi msix msixbundle appx appxbundle msp msu pkg deb rpm")
_add(DEV, "py pyc pyo pyd ipynb js mjs cjs ts tsx jsx vue svelte c h cpp cc cxx hpp hh cs vb fs java kt kts class go rs "
          "rb php pl lua swift m mm dart scala r jl sh bash ps1 psm1 bat cmd sql gd gdshader tscn tres godot uproject "
          "uasset umap unity prefab asset meta sln csproj vcxproj vcxproj.filters props targets pdb ilk obj o a lib "
          "so dylib wasm map gradle cmake make mk toml yaml yml lock gitignore editorconfig blend blend1 fbx glb gltf "
          "stl 3ds max ma mb c4d spp sbs sbsar")
_add(GAMES, "nsp xci nsz cci 3ds cia nds gba gbc gb sfc smc nes n64 z64 v64 gcm rvz wbfs wad chd pbp cso gdi cue")
_add(DEV, "safetensors ckpt gguf ggml onnx ort tflite pt pth h5 keras pb npz npy whl egg model")
_add(OTHER, "parc paq pack wem bnk rbxm rbxl ushaderprecache jsonl vdm pma aot eac upk utoc ucas")
_add(SYSTEM, "sys mui cat inf etl evtx regtrans-ms blf msp-sys manifest mum cdxml admx adml")
_add(TEMP, "tmp temp crdownload part partial download dmp mdmp hdmp chk old-tmp")
_add(BACKUPS, "bak bkp backup old orig wbcat wbverify sav-bak")
_add(OTHER, "dat bin db sqlite sqlite3 db-wal db-shm db-journal ldb log json xml ini cfg conf config ttf otf woff woff2 "
            "fon pak vpk pck bsa ba2 big forge cache idx lnk url html htm css nupkg ttc pf hlp chm sdf mdb accdb "
            "edb jrs jfm sav save torrent")

# Folder hints, matched on the lower-case folder name.
H_NONE, H_APPS, H_GAMES, H_SYSTEM, H_DEV, H_TEMP, H_BACKUP, H_RECYCLE, H_INSTALL = range(9)
HINT_CAT = {H_APPS: APPS, H_GAMES: GAMES, H_SYSTEM: SYSTEM, H_DEV: DEV, H_TEMP: TEMP, H_BACKUP: BACKUPS,
            H_RECYCLE: TEMP, H_INSTALL: INSTALLERS}

GAME_DIRS = {"steamapps", "steamlibrary", "epic games", "gog games", "gog galaxy", "riot games", "xboxgames",
             "ea games", "origin games", "ubisoft game launcher", "rockstar games", "battle.net", "battlestate games",
             ".minecraft", "games", "modifiablewindowsapps", "itch", "amazon games", "heroic", "lutris"}
DEV_DIRS = {"node_modules", ".git", ".venv", "venv", "env-py", "site-packages", "__pycache__", ".gradle", ".m2",
            ".nuget", ".cargo", ".rustup", ".vs", ".idea", "vcpkg", ".conda", "miniconda3", "anaconda3", ".npm",
            ".yarn", ".pnpm-store", "bower_components", ".tox", ".mypy_cache", ".pytest_cache", ".android",
            ".godot", ".import", "deriveddatacache", "intermediate"}
TEMP_DIRS = {"temp", "tmp", "cache", "caches", "code cache", "gpucache", "shadercache", "dxcache", "d3dscache",
             "inetcache", "crashdumps", "crashpad", "npm-cache", "service worker", "cachestorage", "temporary internet files",
             "webcache", "nvidia corporation-cache", "glcache", "logs-tmp", "thumbcache", "squirreltemp", "pip-cache"}
BACKUP_DIRS = {"backup", "backups", "file history", "windowsimagebackup", "windows.old", "old backups"}
INSTALL_DIRS = {"package cache", "downloaded installations", "installers", "setup files"}
APP_DIRS = {"program files", "program files (x86)", "windowsapps", "programs"}
SYSTEM_ROOT_DIRS = {"windows", "system volume information", "recovery", "$winreagent", "$windows.~bt", "$windows.~ws",
                    "$sysreset", "boot", "efi", "perflogs", "$getcurrent"}

PRECEDENCE = {H_NONE: 0, H_APPS: 1, H_INSTALL: 2, H_BACKUP: 3, H_TEMP: 4, H_DEV: 5, H_GAMES: 6, H_RECYCLE: 7, H_SYSTEM: 8}

SYSTEM_ROOT_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log", "dumpstack.log.tmp", "bootmgr",
                     "bootnxt", "memory.dmp"}

INSTALLER_WORDS = ("setup", "install", "installer", "_x64", "-x64", "win64", "win32", "redist", "update")


def dir_hint(parent_hint: int, name: str, depth: int, parent_name: str = "") -> int:
    """Hint for a folder given its parent's hint. depth = 1 for direct children of a drive root."""
    n = name.lower()
    new = H_NONE
    if depth == 1 and n in SYSTEM_ROOT_DIRS:
        new = H_SYSTEM
    elif n == "$recycle.bin":
        new = H_RECYCLE
    elif n in GAME_DIRS and not (n == "games" and depth > 4):
        new = H_GAMES
    elif n in DEV_DIRS or (n == "pkg" and parent_name.lower() == "go"):
        new = H_DEV
    elif n in TEMP_DIRS:
        new = H_TEMP
    elif n in BACKUP_DIRS:
        new = H_BACKUP
    elif n in INSTALL_DIRS:
        new = H_INSTALL
    elif n in APP_DIRS and (n != "programs" or parent_name.lower() == "local"):
        new = H_APPS
    if PRECEDENCE[new] > PRECEDENCE[parent_hint]:
        return new
    return parent_hint


def hint_for_path(path: str) -> tuple[int, int]:
    """Recompute (hint, depth) for an absolute folder path by walking its components."""
    parts = [p for p in path.replace("/", "\\").split("\\") if p]
    hint = H_NONE
    prev = ""
    for depth, part in enumerate(parts[1:], start=1):
        hint = dir_hint(hint, part, depth, prev)
        prev = part
    return hint, max(0, len(parts) - 1)


def split_ext(name: str) -> str:
    i = name.rfind(".")
    if i <= 0 or i == len(name) - 1:
        return ""
    ext = name[i:].lower()
    if len(ext) > 16 or " " in ext:
        return ""
    return ext


def categorize(name: str, ext: str, hint: int, depth: int) -> int:
    if hint in (H_GAMES, H_SYSTEM, H_DEV, H_TEMP, H_BACKUP, H_RECYCLE):
        return HINT_CAT[hint]
    if depth == 0 and name.lower() in SYSTEM_ROOT_FILES:
        return SYSTEM
    cat = _EXT.get(ext)
    if hint == H_INSTALL:
        return INSTALLERS
    if cat == INSTALLERS:
        return INSTALLERS
    if hint == H_APPS:
        return APPS
    if ext == ".exe":
        low = name.lower()
        if any(w in low for w in INSTALLER_WORDS):
            return INSTALLERS
    if cat is None:
        return UNCAT
    return cat


def ext_category(ext: str) -> int:
    return _EXT.get(ext, UNCAT)
