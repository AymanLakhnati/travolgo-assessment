"""Local llama.cpp server wrapper and a resumable, config-hashed prediction runner."""

import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .prompt import EXAMPLES, SYSTEM_PROMPT, USER_TEMPLATE, build_messages, parse_output


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def config_hash(config: dict) -> str:
    return text_sha256(json.dumps(config, sort_keys=True))[:16]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def prompt_fingerprint() -> str:
    return text_sha256(json.dumps([SYSTEM_PROMPT, USER_TEMPLATE, EXAMPLES]))


class LlamaServer:
    """Context manager around `llama-server`, bound to localhost only."""

    def __init__(self, binary_dir: Path, model: Path, args: list[str], port: int, log: Path):
        # Absolute paths: the server is started with its own directory as cwd.
        binary_dir = Path(binary_dir).resolve()
        self.binary = binary_dir / "llama-server.exe"
        if not self.binary.exists():
            self.binary = binary_dir / "llama-server"
        self.model = Path(model).resolve()
        self.args = list(args)
        self.port = port
        self.log = Path(log)
        self.url = f"http://127.0.0.1:{port}"

    def __enter__(self):
        try:
            urllib.request.urlopen(self.url + "/health", timeout=2)
        except (urllib.error.URLError, OSError):
            pass
        else:
            raise RuntimeError(f"another server already answers on port {self.port}")
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.log.open("w", encoding="utf-8")
        command = [str(self.binary), "-m", str(self.model), "--host", "127.0.0.1",
                   "--port", str(self.port), *self.args]
        self.process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=self.handle,
            stderr=subprocess.STDOUT, cwd=str(self.binary.parent),
        )
        deadline = time.time() + 240
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"llama-server exited with {self.process.returncode}; see {self.log}")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=3) as response:
                    if response.status == 200:
                        return self
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        self.__exit__(None, None, None)
        raise RuntimeError(f"llama-server did not become healthy; see {self.log}")

    def __exit__(self, *exc):
        self.process.terminate()
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.handle.close()

    def chat(self, messages: list[dict], sampling: dict, timeout: float = 120) -> dict:
        body = json.dumps({"messages": messages, **sampling}).encode("utf-8")
        request = urllib.request.Request(
            self.url + "/v1/chat/completions", data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))


def predict_one(server: LlamaServer, turn: dict, sampling: dict, attempts: int = 3) -> dict:
    """Run one turn. Transport errors are retried and never stored as model output."""
    messages = build_messages(turn["history"])
    for attempt in range(1, attempts + 1):
        started = time.perf_counter()
        try:
            reply = server.chat(messages, sampling)
            break
        except (urllib.error.URLError, OSError, TimeoutError) as error:
            if attempt == attempts:
                raise RuntimeError(f"{turn['key']}: request failed: {error}") from error
            time.sleep(2)
    latency = time.perf_counter() - started
    choice = reply["choices"][0]
    raw = choice["message"]["content"] or ""
    timings = reply.get("timings") or {}
    usage = reply.get("usage") or {}
    return {
        "key": turn["key"],
        "raw": raw,
        "parsed": parse_output(raw),
        "finish_reason": choice.get("finish_reason"),
        "latency_s": round(latency, 4),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "prompt_tokens_evaluated": timings.get("prompt_n"),
        "prompt_ms": timings.get("prompt_ms"),
        "predicted_ms": timings.get("predicted_ms"),
        "finished_at": utc_now(),
    }


def load_done(path: Path, expected_hash: str) -> dict:
    """Read already-saved predictions; refuse to mix configurations."""
    path = Path(path)
    if not path.exists():
        return {}
    # An interrupted write leaves a partial last line, possibly cut inside a
    # character, so cut at the last newline before decoding.
    data = path.read_bytes()
    complete = data[: data.rfind(b"\n") + 1]
    done = {}
    for line in complete.decode("utf-8").split("\n"):
        if not line.strip():
            continue
        row = json.loads(line)
        if row["config_hash"] != expected_hash:
            raise RuntimeError(f"{path.name} was produced by config {row['config_hash']}, "
                               f"not {expected_hash}; move it aside instead of mixing runs")
        if row["key"] in done:
            raise RuntimeError(f"{path.name}: duplicate key {row['key']}")
        done[row["key"]] = row
    if complete != data:  # drop the partial line only once the file is accepted
        path.write_bytes(complete)
    return done


def append_row(path: Path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
