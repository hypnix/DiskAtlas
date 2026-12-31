# Double-click to open DiskAtlas as a desktop window (no console). Browser version: "Start DiskAtlas.bat".
import ctypes
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webview  # noqa: E402

from diskatlas import store  # noqa: E402
from diskatlas.instance import AlreadyRunning  # noqa: E402
from diskatlas.server import make_server  # noqa: E402


class Api:
    def pick_folder(self):
        win = webview.windows[0]
        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        res = win.create_file_dialog(kind)
        return res[0] if res else None


def start_server():
    for port in range(8830, 8850):
        try:
            return make_server(port, window=True)
        except OSError:
            continue  # taken by another program
    return make_server(0, window=True)  # any free port


def show_window(pid):
    """Bring the window of the running DiskAtlas to the front. False if it has none."""
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def check(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(ctypes.c_void_p(hwnd)) and user32.GetWindowTextLengthW(ctypes.c_void_p(hwnd)):
            found.append(hwnd)
        return True

    user32.EnumWindows(check, None)
    for hwnd in found:
        if user32.IsIconic(ctypes.c_void_p(hwnd)):
            user32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # restore
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
    return bool(found)


def start_or_show():
    """Start the server. If DiskAtlas is already open, bring its window forward instead and return None."""
    deadline = time.monotonic() + 15
    while True:
        try:
            return start_server()
        except AlreadyRunning as e:
            if e.pid and show_window(e.pid):
                return None
            if (e.url and not e.window) or time.monotonic() > deadline:
                raise
            time.sleep(0.2)  # its window is closing (then we take over) or about to appear


def main():
    try:  # one taskbar button with DiskAtlas' own icon, shared with the installed shortcuts
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("hypnix.DiskAtlas")
    except (AttributeError, OSError):
        pass
    try:
        srv = start_or_show()
        if srv is None:
            return
        if sys.stderr is None:  # a window app has no console: keep errors of this session in a file
            sys.stdout = sys.stderr = open(os.path.join(store.DATA_DIR, "diskatlas.log"), "w", encoding="utf-8", buffering=1)
        url = srv.url
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    except AlreadyRunning as e:
        if not e.url:
            return
        url = e.url  # running for a browser: open a window onto it
    here = os.path.dirname(os.path.abspath(__file__))
    icon = os.path.join(here, "web", "icon.ico")
    webview.create_window("DiskAtlas", url, js_api=Api(), width=1480, height=920,
                          min_size=(1100, 680), background_color="#0E1014", text_select=True)
    webview.start(icon=icon if os.path.exists(icon) else None)


if __name__ == "__main__":
    main()
