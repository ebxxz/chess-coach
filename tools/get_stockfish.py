"""Download the chess engine for Windows to engine/stockfish.exe. start.bat runs this on the first start."""
import hashlib
import platform
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "engine" / "stockfish.exe"
URL = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
FILES = {       # processor: (file, SHA-256 as published with the release)
    "AMD64": ("stockfish-windows-x86-64-universal.zip",
              "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7"),
    "ARM64": ("stockfish-windows-arm64-universal.zip",
              "8372ad3f0d7276deb2c70f801f541ec7db463219fc6d9c7592864e542aa4f401")}


def main():
    if platform.machine().upper() not in FILES:
        sys.exit(f"There is no ready-made Stockfish for this processor ({platform.machine()}).")
    name, checksum = FILES[platform.machine().upper()]
    print("Downloading the Stockfish chess engine (about 80 MB)...", flush=True)
    with tempfile.TemporaryFile() as f:
        try:
            with urllib.request.urlopen(URL + name, timeout=60) as r:
                shutil.copyfileobj(r, f)
        except OSError as e:
            sys.exit(f"The download failed ({e}). Check the internet connection and start again.")
        f.seek(0)
        if hashlib.file_digest(f, "sha256").hexdigest() != checksum:
            sys.exit("The download is damaged or not the expected file. Start again to retry.")
        with zipfile.ZipFile(f) as z:
            exe = max((i for i in z.infolist() if i.filename.lower().endswith(".exe")), key=lambda i: i.file_size)
            TARGET.parent.mkdir(exist_ok=True)
            part = TARGET.with_suffix(".part")
            with z.open(exe) as source, open(part, "wb") as out:
                shutil.copyfileobj(source, out)
            part.replace(TARGET)        # only a complete file gets the final name
            for text in ("Copying.txt", "AUTHORS"):
                (TARGET.parent / text).write_bytes(z.read("stockfish/" + text))


if __name__ == "__main__":
    main()
