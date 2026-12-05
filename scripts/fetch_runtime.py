"""Download the exact inference stack used for the results (Windows, NVIDIA GPU).

    python scripts/fetch_runtime.py --runtime <directory outside the repository>

Fetches llama.cpp b5046 (CUDA 11.7 build plus its CUDA runtime) and the pinned
Qwen2.5-1.5B-Instruct GGUF, verifies every SHA-256, and unpacks the binaries to
<runtime>/llama-b5046/. About 1.6 GB of downloads.
"""

import argparse
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo import experiment as E  # noqa: E402
from travolgo.llm import file_sha256  # noqa: E402


def fetch(url: str, target: Path, expected: str) -> None:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        print(f"downloading {url}", flush=True)
        with urllib.request.urlopen(url, timeout=120) as response, partial.open("wb") as handle:
            shutil.copyfileobj(response, handle, 1 << 20)
        partial.replace(target)
    actual = file_sha256(target)
    if actual != expected:
        raise SystemExit(f"checksum mismatch for {target.name}: {actual}")
    print(f"verified {target.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, type=Path)
    args = parser.parse_args()
    tag = E.RUNTIME["tag"]
    release = f"https://github.com/ggml-org/llama.cpp/releases/download/{tag}"
    binaries = args.runtime / f"llama-{tag}"
    for name, digest in E.RUNTIME["downloads"].items():
        archive = args.runtime / "downloads" / name
        fetch(f"{release}/{name}", archive, digest)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(binaries)
    model = E.MODEL
    fetch(f"https://huggingface.co/{model['repo']}/resolve/{model['revision']}/{model['file']}",
          args.runtime / "models" / model["file"], model["sha256"])
    print(f"ready: {args.runtime}")


if __name__ == "__main__":
    main()
