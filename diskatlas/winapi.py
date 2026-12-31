"""Thin Windows API layer: drives, volumes, Recycle Bin, shell actions, clipboard, thread priority.

Everything here uses ctypes or a single PowerShell query so the app has no native build step.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
import time
import uuid
from ctypes import wintypes

from .paths import plain

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

CREATE_NO_WINDOW = 0x08000000
WINDIR = os.environ.get("SystemRoot", r"C:\Windows")
# full paths, so a program with the same name in the current folder is never started instead
EXPLORER = os.path.join(WINDIR, "explorer.exe")
POWERSHELL = os.path.join(WINDIR, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")

DRIVE_TYPES = {0: "unknown", 1: "no root", 2: "removable", 3: "fixed", 4: "network", 5: "optical", 6: "ramdisk"}

# File attribute bits (from scandir's st_file_attributes)
FA_READONLY = 0x1
FA_HIDDEN = 0x2
FA_SYSTEM = 0x4
FA_DIRECTORY = 0x10
FA_ARCHIVE = 0x20
FA_TEMPORARY = 0x100
FA_SPARSE = 0x200
FA_REPARSE = 0x400
FA_COMPRESSED = 0x800
FA_OFFLINE = 0x1000
FA_NOT_INDEXED = 0x2000
FA_ENCRYPTED = 0x4000
FA_PINNED = 0x80000
FA_UNPINNED = 0x100000
FA_RECALL_ON_OPEN = 0x40000
FA_RECALL_ON_DATA_ACCESS = 0x400000
CLOUD_ONLY_MASK = FA_OFFLINE | FA_RECALL_ON_OPEN | FA_RECALL_ON_DATA_ACCESS

ATTR_NAMES = [
    (FA_READONLY, "Read-only"), (FA_HIDDEN, "Hidden"), (FA_SYSTEM, "System"), (FA_ARCHIVE, "Archive"),
    (FA_TEMPORARY, "Temporary"), (FA_SPARSE, "Sparse"), (FA_REPARSE, "Reparse point"),
    (FA_COMPRESSED, "Compressed"), (FA_OFFLINE, "Offline"), (FA_NOT_INDEXED, "Not content-indexed"),
    (FA_ENCRYPTED, "Encrypted"), (FA_PINNED, "Always keep on device"), (FA_UNPINNED, "Online-only"),
    (FA_RECALL_ON_DATA_ACCESS, "Cloud file (not downloaded)"),
]


ALLOC_MASK = FA_SPARSE | FA_COMPRESSED | CLOUD_ONLY_MASK

kernel32.GetCompressedFileSizeW.restype = wintypes.DWORD
kernel32.GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]


def on_disk_size(path: str) -> int | None:
    """Bytes actually allocated for a sparse / compressed / cloud file (None if unknown)."""
    high = wintypes.DWORD(0)
    low = kernel32.GetCompressedFileSizeW(path, ctypes.byref(high))
    if low == 0xFFFFFFFF and ctypes.get_last_error() != 0:
        return None
    return (high.value << 32) | low


def attr_names(attrs: int) -> list[str]:
    return [name for bit, name in ATTR_NAMES if attrs & bit]


# ---------------------------------------------------------------- drives

def _volume_info(root: str):
    label = ctypes.create_unicode_buffer(261)
    fs = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD()
    maxlen = wintypes.DWORD()
    flags = wintypes.DWORD()
    ok = kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), label, 261, ctypes.byref(serial),
                                        ctypes.byref(maxlen), ctypes.byref(flags), fs, 261)
    if not ok:
        return None
    return {"label": label.value, "fs": fs.value, "serial": f"{serial.value:08X}", "flags": flags.value}


def _space(root: str):
    free_caller = ctypes.c_ulonglong()
    total = ctypes.c_ulonglong()
    free = ctypes.c_ulonglong()
    if not kernel32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), ctypes.byref(free_caller), ctypes.byref(total), ctypes.byref(free)):
        return None
    return total.value, free.value


def logical_drives() -> list[dict]:
    """Fast part of drive detection (no PowerShell): letters, type, capacity, filesystem."""
    buf = ctypes.create_unicode_buffer(1024)
    n = kernel32.GetLogicalDriveStringsW(1024, buf)
    roots = [r for r in buf[:n].split("\x00") if r]
    out = []
    old_mode = kernel32.SetErrorMode(0x0001 | 0x8000)  # no "insert disk" popups for empty card readers
    try:
        for root in roots:
            dtype = DRIVE_TYPES.get(kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)), "unknown")
            info = _volume_info(root)
            space = _space(root) if info else None
            d = {
                "root": root, "letter": root[0], "drive_type": dtype,
                "label": info["label"] if info else "", "fs": info["fs"] if info else "",
                "serial": info["serial"] if info else "", "ready": bool(info and space),
                "total": space[0] if space else 0, "free": space[1] if space else 0,
            }
            d["used"] = d["total"] - d["free"]
            d["pct"] = round(100 * d["used"] / d["total"], 1) if d["total"] else 0
            out.append(d)
    finally:
        kernel32.SetErrorMode(old_mode)
    return out


_PS_QUERY = r"""
$ErrorActionPreference = 'SilentlyContinue'
$disks = @(Get-PhysicalDisk | ForEach-Object {
  $r = $null
  try { $r = $_ | Get-StorageReliabilityCounter -ErrorAction Stop } catch {}
  [pscustomobject]@{ DeviceId=$_.DeviceId; FriendlyName=$_.FriendlyName; MediaType="$($_.MediaType)"; BusType="$($_.BusType)";
    HealthStatus="$($_.HealthStatus)"; OperationalStatus="$($_.OperationalStatus)"; Size=$_.Size; SpindleSpeed=$_.SpindleSpeed;
    Temperature=$(if($r){$r.Temperature}else{$null}); Wear=$(if($r){$r.Wear}else{$null}); PowerOnHours=$(if($r){$r.PowerOnHours}else{$null});
    ReadErrorsUncorrected=$(if($r){$r.ReadErrorsUncorrected}else{$null}) }
})
$parts = @(Get-Partition | ForEach-Object { [pscustomobject]@{ DiskNumber=$_.DiskNumber; PartitionNumber=$_.PartitionNumber;
  DriveLetter="$($_.DriveLetter)"; Size=$_.Size; Type="$($_.Type)"; IsBoot=$_.IsBoot; IsSystem=$_.IsSystem;
  AccessPaths=@($_.AccessPaths) } })
$vols = @(Get-Volume | ForEach-Object { [pscustomobject]@{ DriveLetter="$($_.DriveLetter)"; Label=$_.FileSystemLabel;
  FileSystem=$_.FileSystem; Size=$_.Size; Remaining=$_.SizeRemaining; Health="$($_.HealthStatus)"; Path=$_.Path } })
[pscustomobject]@{ disks=$disks; partitions=$parts; volumes=$vols } | ConvertTo-Json -Depth 4 -Compress
"""

_hw_cache: dict = {"ts": 0, "data": None}
_hw_lock = threading.Lock()


def hardware_info(max_age: float = 300) -> dict | None:
    """Physical disk media type / bus / health + partitions. Slow (~1-3 s), so cached."""
    with _hw_lock:
        if _hw_cache["data"] is not None and time.time() - _hw_cache["ts"] < max_age:
            return _hw_cache["data"]
        try:
            res = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", _PS_QUERY],
                                 capture_output=True, text=True, timeout=45, creationflags=CREATE_NO_WINDOW)
            data = json.loads(res.stdout) if res.stdout.strip() else None
        except Exception:
            data = None
        if data is not None:
            for key in ("disks", "partitions", "volumes"):
                v = data.get(key)
                data[key] = v if isinstance(v, list) else ([v] if v else [])
        _hw_cache.update(ts=time.time(), data=data)
        return data


def detect_drives(with_hardware: bool = True) -> dict:
    drives = logical_drives()
    hw = hardware_info() if with_hardware else None
    extra_partitions = []
    if hw:
        disks = {str(d.get("DeviceId")): d for d in hw["disks"]}
        for p in hw["partitions"]:
            letter = (p.get("DriveLetter") or "").strip()
            disk = disks.get(str(p.get("DiskNumber")))
            if letter:
                for d in drives:
                    if d["letter"].upper() == letter.upper() and disk:
                        d["physical"] = {
                            "name": disk.get("FriendlyName"), "media": disk.get("MediaType"), "bus": disk.get("BusType"),
                            "health": disk.get("HealthStatus"), "status": disk.get("OperationalStatus"),
                            "size": disk.get("Size"), "temperature": disk.get("Temperature"), "wear": disk.get("Wear"),
                            "power_on_hours": disk.get("PowerOnHours"), "read_errors": disk.get("ReadErrorsUncorrected"),
                            "disk_number": p.get("DiskNumber"), "is_boot": p.get("IsBoot"), "is_system": p.get("IsSystem"),
                        }
            else:
                extra_partitions.append({
                    "disk": p.get("DiskNumber"), "number": p.get("PartitionNumber"), "size": p.get("Size"),
                    "type": p.get("Type"), "disk_name": disk.get("FriendlyName") if disk else None,
                    "paths": [a for a in (p.get("AccessPaths") or []) if a and not a.startswith("\\\\?\\Volume")],
                })
    for d in drives:
        phys = d.get("physical") or {}
        media, bus = (phys.get("media") or "").upper(), (phys.get("bus") or "").upper()
        if d["drive_type"] == "removable":
            kind = "Removable"
        elif d["drive_type"] == "network":
            kind = "Network"
        elif d["drive_type"] == "optical":
            kind = "Optical"
        elif bus in ("USB", "SD", "MMC", "1394"):
            kind = "External " + ("SSD" if media == "SSD" else "HDD" if media == "HDD" else "drive")
        elif media in ("SSD", "HDD"):
            kind = media + (" (NVMe)" if bus == "NVME" else "")
        else:
            kind = "Fixed"
        d["kind"] = kind
    return {"drives": drives, "partitions": extra_partitions, "hardware_ok": hw is not None}


# ---------------------------------------------------------------- Recycle Bin

class SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_bin_info(root: str | None = None) -> dict:
    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(SHQUERYRBINFO)
    hr = shell32.SHQueryRecycleBinW(ctypes.c_wchar_p(root) if root else None, ctypes.byref(info))
    if hr != 0:
        return {"ok": False, "size": 0, "items": 0}
    return {"ok": True, "size": info.i64Size, "items": info.i64NumItems}


def empty_recycle_bin(root: str | None = None) -> bool:
    flags = 0x1 | 0x2 | 0x4  # no confirmation (the app asks), no progress UI, no sound
    hr = shell32.SHEmptyRecycleBinW(None, ctypes.c_wchar_p(root) if root else None, flags)
    return hr in (0, -2147418113)  # S_OK or E_UNEXPECTED (already empty)


# ---------------------------------------------------------------- file operations

class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def _bin_capacity(volume_root: str, total: int) -> int:
    """How many bytes the Recycle Bin of this volume may hold; 0 when it is switched off."""
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer") as k:
                if winreg.QueryValueEx(k, "NoRecycleFiles")[0]:
                    return 0
        except OSError:
            pass
    name = ctypes.create_unicode_buffer(64)
    if kernel32.GetVolumeNameForVolumeMountPointW(ctypes.c_wchar_p(volume_root), name, 64):
        guid = name.value[name.value.find("{"):].rstrip("\\")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + "\\Volume\\" + guid) as k:
                try:
                    if winreg.QueryValueEx(k, "NukeOnDelete")[0]:
                        return 0
                except OSError:
                    pass
                return int(winreg.QueryValueEx(k, "MaxCapacity")[0]) * 1024 ** 2
        except OSError:
            pass
    return total // 20  # no setting stored yet: assume Windows' smallest default, 5% of the drive


def recycle_problem(path: str, size: int, longest: int) -> str | None:
    """Why Windows would erase this instead of recycling it (it does so without failing), or None.
    size = logical bytes, longest = length of the longest path inside."""
    p = plain(path)
    if p.startswith("\\\\"):
        return "Network locations have no Recycle Bin"
    if longest >= 260 or p != p.rstrip(". "):
        return "The Recycle Bin cannot hold this path (too long, or an unusual name)"
    buf = ctypes.create_unicode_buffer(261)
    if not kernel32.GetVolumePathNameW(ctypes.c_wchar_p(p), buf, 261):
        return "Could not check the Recycle Bin of this drive"
    root = buf.value
    if kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) != 3:
        return "This drive has no Recycle Bin"
    space, info = _space(root), recycle_bin_info(root)
    if not space or not info["ok"]:
        return "Could not check the Recycle Bin of this drive"
    cap = _bin_capacity(root, space[0])
    if not cap:
        return "The Recycle Bin is switched off for this drive"
    if size > cap:
        return "Too big for the Recycle Bin"
    if size + info["size"] > cap:
        return "The Recycle Bin does not have enough room left; empty it first"
    return None


def send_to_recycle_bin(path: str, size: int = 0, longest: int = 0) -> tuple[bool, str]:
    """Move one file or folder to the Recycle Bin (undoable). Refuses when Windows would erase it instead."""
    if not os.path.lexists(path):
        return False, "No longer exists"
    why = recycle_problem(path, size, max(longest, len(plain(path))))
    if why:
        return False, why + ". Nothing was deleted; choose 'Delete permanently' if you are sure"
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = path + "\x00\x00"
    # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI | WANTNUKEWARNING (Windows asks before erasing for good)
    op.fFlags = 0x40 | 0x10 | 0x4 | 0x400 | 0x4000
    rc = shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0:
        return False, f"Windows could not recycle it (code 0x{rc:X}); it may be in use or too long a path"
    if op.fAnyOperationsAborted:
        return False, "Cancelled"
    if os.path.lexists(path):
        return False, "Still present after recycling (in use?)"
    return True, "Moved to Recycle Bin"


def open_path(path: str) -> None:
    os.startfile(path)


def reveal_in_explorer(path: str) -> None:
    if os.path.isdir(path) and not os.path.isfile(path):
        subprocess.Popen([EXPLORER, path], creationflags=CREATE_NO_WINDOW)
    else:
        subprocess.Popen(f'"{EXPLORER}" /select,"{path}"', creationflags=CREATE_NO_WINDOW)


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def show_properties(path: str) -> bool:
    """Open the Windows Properties dialog. It lives on its own thread with a message loop."""
    done = threading.Event()
    result = {"ok": False}

    def worker():
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx(None, 0x2)
        sei = SHELLEXECUTEINFOW()
        sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
        sei.fMask = 0x0000000C  # SEE_MASK_INVOKEIDLIST
        sei.lpVerb = "properties"
        sei.lpFile = path
        sei.nShow = 1
        result["ok"] = bool(shell32.ShellExecuteExW(ctypes.byref(sei)))
        done.set()
        # Keep the thread (and its COM apartment) alive while the dialog is open.
        msg = wintypes.MSG()
        end = time.time() + 3600
        while time.time() < end:
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            else:
                time.sleep(0.05)

    threading.Thread(target=worker, daemon=True).start()
    done.wait(5)
    return result["ok"]


# ---------------------------------------------------------------- clipboard

kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.OpenClipboard.argtypes = [wintypes.HWND]


def copy_to_clipboard(text: str) -> bool:
    data = text.encode("utf-16-le") + b"\x00\x00"
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        return bool(user32.SetClipboardData(13, h))  # CF_UNICODETEXT
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------- priority

kernel32.GetCurrentThread.restype = wintypes.HANDLE
kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]


def set_background_priority(on: bool = True) -> bool:
    """THREAD_MODE_BACKGROUND lowers both CPU and disk I/O priority for the calling thread."""
    return bool(kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 0x00010000 if on else 0x00020000))


_FOLDER_IDS = {
    "home": "5E6C858F-0E22-4760-9AFE-EA3317B67173", "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB", "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "localappdata": "F1B32785-6FBA-4FCF-9D55-7B8E7F157091",
    "locallow": "A520A1A4-1780-4FF6-BD18-167343C5AF16", "appdata": "3EB685DB-65F9-4CF6-A03A-E3EF65729F3D",
    "users": "0762D272-C50A-4BB0-A382-697DCD729B80", "public": "DFDF76A2-C82A-4D63-906A-5644AC457385",
    "program_data": "62AB5D82-FDC1-4DC3-A9DD-070D1D495D97", "onedrive": "A52BBA46-E9E1-435F-B3D9-28DAA648C0F6",
}
_folders_cache: dict = {"ts": 0.0, "data": None}


def _known_folder(guid: str) -> str | None:
    """Where Windows really keeps a folder (Desktop and Documents are often moved into OneDrive)."""
    ptr = ctypes.c_wchar_p()
    fid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0x4000, None, ctypes.byref(ptr))  # KF_FLAG_DONT_VERIFY
    value = ptr.value if hr == 0 else None
    ctypes.windll.ole32.CoTaskMemFree(ptr)
    return value


def known_folders() -> dict:
    if _folders_cache["data"] and time.time() - _folders_cache["ts"] < 60:
        return dict(_folders_cache["data"])
    home = os.path.expanduser("~")
    temp = os.environ.get("TEMP", os.path.join(home, "AppData", "Local", "Temp"))
    try:
        temp = plain(os.path.realpath(temp))  # TEMP is often stored as a short name (C:\\Users\\LONGNA~1\\...)
    except OSError:
        pass
    data = {
        "home": home,
        "downloads": os.path.join(home, "Downloads"),
        "desktop": os.path.join(home, "Desktop"),
        "documents": os.path.join(home, "Documents"),
        "windir": os.environ.get("WINDIR", WINDIR),
        "program_files": os.environ.get("ProgramFiles", r"C:\Program Files"),
        "program_files_x86": os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        "program_data": os.environ.get("ProgramData", r"C:\ProgramData"),
        "appdata": os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming")),
        "localappdata": os.environ.get("LOCALAPPDATA", os.path.join(home, "AppData", "Local")),
        "locallow": os.path.join(home, "AppData", "LocalLow"),
        "users": os.path.dirname(home),
    }
    for key, guid in _FOLDER_IDS.items():
        found = _known_folder(guid)
        if found:
            data[key] = found
    data["temp"] = temp
    _folders_cache.update(ts=time.time(), data=data)
    return dict(data)
