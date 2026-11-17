# Double-click to open DiskAtlas as a desktop window (no console). Browser version: "Start DiskAtlas.bat".
import os
import socket
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import webview  # noqa: E402

from diskatlas.server import make_server  # noqa: E402


class Api:
    def pick_folder(self):
        win = webview.windows[0]
        kind = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        res = win.create_file_dialog(kind)
        return res[0] if res else None


def free_port(preferred=8830):
    for port in [preferred] + list(range(8831, 8850)):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


def main():
    port = free_port()
    srv = make_server(port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here = os.path.dirname(os.path.abspath(__file__))
    icon = os.path.join(here, "web", "icon.ico")
    webview.create_window("DiskAtlas", f"http://localhost:{port}/", js_api=Api(), width=1480, height=920,
                          min_size=(1100, 680), background_color="#0E1014", text_select=True)
    webview.start(icon=icon if os.path.exists(icon) else None)


if __name__ == "__main__":
    main()
