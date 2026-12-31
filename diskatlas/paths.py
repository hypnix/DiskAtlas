"""Path handling for anything that touches real files.

One folder can be written many ways (C:\\Windows, \\\\?\\C:\\Windows, C:\\PROGRA~1, \\\\localhost\\C$\\Windows, a
junction, a subst drive). Safety checks must see through all of them, so they compare `norm`, `canon` and
the file's identity on disk instead of the text the caller sent.
"""
from __future__ import annotations

import os
import re
import stat

NAME_SURROGATE = 0x20000000  # reparse tags that stand for another location (junctions, symlinks)
BAD_CHAR = "\ufffd"


def long(path: str) -> str:
    """Extended-length form: no 260-character limit, and names are taken literally."""
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def plain(path: str) -> str:
    """The everyday form of a path: no \\\\?\\ or \\\\.\\ prefix."""
    if path[:8].upper() == "\\\\?\\UNC\\":
        return "\\\\" + path[8:]
    if path.startswith(("\\\\?\\", "\\\\.\\")):
        return path[4:]
    return path


def problem(path) -> str | None:
    """Why this path may not be used for deleting, or None if it is a complete, literal path."""
    if not isinstance(path, str) or not path:
        return "Missing path"
    if BAD_CHAR in path:
        return "The name contains characters Windows itself treats as invalid; delete it another way"
    if "\0" in path or "/" in path:
        return "Not a valid Windows path"
    p = plain(path)
    if not re.match(r"[A-Za-z]:\\|\\\\[^\\]+\\[^\\]+", p):
        return "Not a complete path"
    if any(seg in (".", "..") for seg in p.split("\\")):
        return "Not a complete path"
    return None


def norm(path: str) -> str:
    """Lower-case absolute form for comparing. Administrative shares (\\\\pc\\C$) count as that drive."""
    p = plain(path)
    m = re.match(r"\\\\[^\\]+\\([A-Za-z])\$(?=\\|$)", p)
    if m:
        p = m.group(1) + ":\\" + p[m.end():].lstrip("\\")
    return os.path.normcase(os.path.abspath(p)).rstrip("\\")


def is_link(path: str) -> bool:
    try:
        st = os.lstat(long(path))
    except (OSError, ValueError):
        return False
    return bool(st.st_file_attributes & 0x400 and st.st_reparse_tag & NAME_SURROGATE)


def canon(path: str) -> str:
    """norm() after resolving short names, junctions, symlinks and subst drives. A link itself is not
    resolved, only the folders leading to it, because deleting a link leaves its target alone."""
    p = long(plain(path).rstrip("\\") + ("\\" if len(plain(path).rstrip("\\")) == 2 else ""))
    try:
        if is_link(p):
            head, tail = os.path.split(p)
            return norm(os.path.join(os.path.realpath(head), tail))
        return norm(os.path.realpath(p))
    except (OSError, ValueError):
        return norm(path)


def identity(path: str):
    """(volume, file id), equal for every spelling of the same file; None if unknown."""
    try:
        st = os.stat(long(path))
    except (OSError, ValueError):
        return None
    return (st.st_dev, st.st_ino) if st.st_ino else None


def gone(path: str) -> bool:
    """True only when the path certainly does not exist ("access denied" is not "gone")."""
    try:
        os.lstat(long(path))
        return False
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False


def is_real_dir(st) -> bool:
    return stat.S_ISDIR(st.st_mode) and not (st.st_file_attributes & 0x400 and st.st_reparse_tag & NAME_SURROGATE)


def clean(text: str) -> str:
    """NTFS allows names that are not valid Unicode; SQLite does not. Such characters become U+FFFD."""
    if text.isascii():
        return text
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
