"""Download the pinned MultiWOZ 2.2 dev/test files and build the evaluation sets.

    python scripts/prepare_data.py --raw <download directory>

Every download is verified against a pinned SHA-256. The script writes
data/eval/{dev,test}_hotel.jsonl, the 200-turn repeat sample and a manifest.
"""

import argparse
import hashlib
import json
import random
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo.data import build_split, write_jsonl  # noqa: E402

REPO = "budzianowski/multiwoz"
COMMIT = "fe0c8e65cfcd8462bd33c86e35f21addc84ca82b"
BASE = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}"

FILES = {
    "test/dialogues_001.json": "d6f43876cf130fdb2dfa8f96bc056b0995354137f02122e004925d01264ed386",
    "test/dialogues_002.json": "89af95d8f596a448e733d59b31be78f1dd1632eddd99d5cb298a3fcb1ac9d185",
    "dev/dialogues_001.json": "e7ddb563e4da5766ea820cc826dead77e7ca219c19b761e218d62d9c999a252e",
    "dev/dialogues_002.json": "ede6a2c17fd6c5846214b8cabc1ef8f7cc8be01cfbacaa162bcafec9e87724e9",
}

SAMPLE_SIZE = 200
SAMPLE_SEED = 20261205


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(raw: Path) -> None:
    for name, expected in FILES.items():
        target = raw / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".part")
            with urllib.request.urlopen(f"{BASE}/data/MultiWOZ_2.2/{name}", timeout=120) as response:
                with partial.open("wb") as handle:
                    shutil.copyfileobj(response, handle)
            partial.replace(target)
        actual = sha256(target)
        if actual != expected:
            raise SystemExit(f"checksum mismatch for {name}: {actual}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, type=Path, help="directory for upstream downloads")
    args = parser.parse_args()
    fetch(args.raw)

    out = ROOT / "data" / "eval"
    manifest = {
        "upstream": f"https://github.com/{REPO}",
        "commit": COMMIT,
        "license": "MIT (see data/LICENSE.multiwoz)",
        "source_sha256": FILES,
        "splits": {},
    }
    for split in ("dev", "test"):
        records = build_split(args.raw / split, split)
        path = out / f"{split}_hotel.jsonl"
        write_jsonl(path, records)
        manifest["splits"][split] = {
            "dialogues": len({r["dialogue_id"] for r in records}),
            "user_turns": len(records),
            "empty_state_turns": sum(not r["gold"] for r in records),
            "sha256": sha256(path),
        }
        if split == "test":
            keys = sorted(r["key"] for r in records)
            sample = sorted(random.Random(SAMPLE_SEED).sample(keys, SAMPLE_SIZE))
            (out / "repeat_sample_200.json").write_text(
                json.dumps({"seed": SAMPLE_SEED, "population": len(keys), "keys": sample}, indent=1) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            manifest["repeat_sample"] = {"seed": SAMPLE_SEED, "size": len(sample)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(manifest["splits"], indent=2))


if __name__ == "__main__":
    main()
