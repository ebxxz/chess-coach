"""python -m coach [--port N] [--no-browser]"""
import argparse
import logging
import signal
import sys
import threading
import webbrowser

from .server import App, Server


def main():
    ap = argparse.ArgumentParser(prog="python -m coach", description="Your local chess coach.")
    ap.add_argument("--port", type=int, default=8137)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")

    app = App()
    try:
        server = Server(app, args.port)
    except (OSError, OverflowError) as e:
        sys.exit(f"Port {args.port} cannot be used ({e}). Is Chess Coach already running? "
                 f"Open http://127.0.0.1:{args.port} or choose another one with --port.")
    url = f"http://127.0.0.1:{server.server_address[1]}"

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    app.start()
    print(f"Chess Coach is running at {url}  (Ctrl-C to stop)", flush=True)
    if not args.no_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...", flush=True)
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)     # a second Ctrl-C must not interrupt the clean-up
        server.server_close()
        app.close()


if __name__ == "__main__":
    main()
