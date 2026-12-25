"""Build dist/ChessCoach-windows.zip on Windows: the app with its own Python and Stockfish, nothing to install."""
import hashlib
import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "Chess Coach"
PYTHON = "3.13.17"
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
PARTS = ("coach", "data", "web", "LICENSE", "README.md", "requirements.txt", "start.bat")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    # Only files under version control, so that nobody's own games can end up in the ZIP.
    files = subprocess.run(["git", "ls-files", "-z", *PARTS], cwd=ROOT, check=True, capture_output=True, text=True)
    for name in filter(None, files.stdout.split("\0")):
        (OUT / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, OUT / name)

    with urllib.request.urlopen(f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip",
                                timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != PYTHON_SHA256:
        sys.exit("The Python download is not the expected file.")
    zipfile.ZipFile(io.BytesIO(data)).extractall(OUT / "python")
    packages = OUT / "python" / "packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", packages, "-r",
                    ROOT / "requirements.txt"], check=True)
    # This file alone decides where the bundled Python looks for modules.
    next((OUT / "python").glob("python*._pth")).write_text("python313.zip\n.\npackages\n..\n")

    if not (ROOT / "engine" / "stockfish.exe").exists():
        subprocess.run([sys.executable, ROOT / "tools" / "get_stockfish.py"], check=True)
    shutil.copytree(ROOT / "engine", OUT / "engine")
    (OUT / "engine" / "SOURCE.txt").write_text(
        "Stockfish 19, unchanged. Source: https://github.com/official-stockfish/Stockfish/tree/sf_19\n")
    print(shutil.make_archive(str(ROOT / "dist" / "ChessCoach-windows"), "zip", OUT.parent, OUT.name))


if __name__ == "__main__":
    main()
