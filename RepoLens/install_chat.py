"""Optional local Qwen model for offline chat. Does not read indexed code."""
from pathlib import Path
import hashlib
import shutil
from urllib.request import urlopen
import json
import os

PIN = "f86cb2c1fa58255f8052cc32aeede1b7482d4361"
REPO = "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF"
NAME = "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"
FILE = Path(__file__).resolve().parent / "models" / NAME


def install():
    FILE.parent.mkdir(exist_ok=True)
    with urlopen("https://huggingface.co/api/models/"+REPO+"/revision/"+PIN+"?blobs=true",timeout=40) as r:
        metadata = json.load(r)
    entry = next(f for f in metadata["siblings"] if f["rfilename"].lower()==NAME)
    ref = metadata["sha"]
    print(ref, entry["rfilename"], entry["size"], flush=True)
    target = FILE.with_suffix(".part")
    if not FILE.exists() or FILE.stat().st_size != entry["size"]:
        with urlopen(f"https://huggingface.co/{REPO}/resolve/{ref}/{entry['rfilename']}", timeout=180) as r, target.open("wb") as f:
            shutil.copyfileobj(r, f)
    else:
        target = FILE
    with target.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != entry["lfs"]["sha256"]:
            raise ValueError("Checksum mismatch")
    if target != FILE:
        os.replace(target, FILE)
    print("Local chat model ready")


if __name__ == "__main__":
    install()
