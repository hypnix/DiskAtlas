"""Run DiskAtlas in your browser. The desktop window version is DiskAtlas.pyw."""
import argparse
import os
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8830)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--data-dir", help="keep scans in another folder (default: %%LOCALAPPDATA%%\\DiskAtlas)")
    args = ap.parse_args()
    if args.data_dir:
        os.environ["DISKATLAS_DATA"] = os.path.abspath(args.data_dir)  # read when diskatlas is imported
    from diskatlas.instance import AlreadyRunning
    from diskatlas.server import make_server

    try:
        srv = make_server(args.port)
    except AlreadyRunning as e:
        print("DiskAtlas is already running", flush=True)
        if e.url and not args.no_browser:
            webbrowser.open(e.url)
        raise SystemExit(0)
    except OSError as e:
        raise SystemExit(f"Port {args.port} is in use by another program ({e.strerror}). Try: python serve.py --port 8840")
    # the address contains a key that changes on every launch; without it the page does not open
    print("DiskAtlas running at", srv.url, flush=True)
    if not args.no_browser:
        webbrowser.open(srv.url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
