"""Install a pinned multilingual E5 ONNX model; never reads repository contents."""
import hashlib
import json
import os
from pathlib import Path
import shutil
from urllib.request import urlopen

REPO = "Xenova/multilingual-e5-small"
REV = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
DEST = Path(__file__).resolve().parent / "models" / "e5"
FILES = ("tokenizer.json", "onnx/model_quantized.onnx")


def install():
    DEST.mkdir(parents=True, exist_ok=True)
    with urlopen(f"https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true", timeout=35) as r:
        metadata = {f["rfilename"]: f for f in json.load(r)["siblings"]}
    for name in FILES:
        out = DEST / Path(name).name
        part = out.with_suffix(out.suffix + ".part")
        print("Installing", name, flush=True)
        item = metadata[name]
        if not out.exists() or out.stat().st_size != item["size"]:
            with urlopen(f"https://huggingface.co/{REPO}/resolve/{REV}/{name}",timeout=100) as r, part.open("wb") as f:
                shutil.copyfileobj(r, f)
            candidate = part
        else:
            candidate = out
        if candidate.stat().st_size != item["size"]:
            raise ValueError("Incomplete model download")
        if "lfs" in item:
            with candidate.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            if digest != item["lfs"]["sha256"]:
                raise ValueError("Model checksum mismatch")
        if candidate == part:
            os.replace(part, out)
        print(name, item["size"], flush=True)
    (DEST / "revision").write_text(REV, encoding="ascii")


if __name__ == "__main__":
    install()
