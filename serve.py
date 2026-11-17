"""Run DiskAtlas in your browser (http://localhost:8830). The desktop window version is DiskAtlas.pyw."""
import argparse
import os
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from diskatlas.server import make_server  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8830)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    url = f"http://localhost:{args.port}/"
    try:
        srv = make_server(args.port)
    except OSError:
        print("DiskAtlas is already running at", url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        raise SystemExit(0)
    print("DiskAtlas running at", url, flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
