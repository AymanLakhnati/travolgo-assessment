"""The frozen experiment design: pinned runtime, conditions, seeds and run plan."""

import random

from .prompt import build_grammar

RUNTIME = {
    "engine": "llama.cpp",
    "tag": "b5046",
    "commit": "74d4f5b041ad837153b0e90fc864b8290e01d8d5",
    "license": "MIT",
    "downloads": {
        "llama-b5046-bin-win-cuda-cu11.7-x64.zip":
            "4bcca006a07b6122f18dd832077537bcca698b721c1be29a238b3dabf62d96bc",
        "cudart-llama-bin-win-cu11.7-x64.zip":
            "e7072996188af75406b8d34d1948188d9b2d430851b4adb83424bbe0fcd8c785",
    },
}

MODEL = {
    "repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
    "revision": "91cad51170dc346986eccefdc2dd33a9da36ead9",
    "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    "license": "Apache-2.0",
}

# One sequential slot: latency is not blurred by queueing, and the only moving
# parts between runs are the seed and the order in which requests arrive.
SERVER_ARGS = ["-ngl", "99", "-c", "4096", "--parallel", "1", "--threads", "6"]

SEEDS = [101, 202, 303, 404, 505]

BASE_SAMPLING = {
    "top_k": 20,
    "top_p": 0.8,
    "min_p": 0.0,
    "typical_p": 1.0,
    "repeat_penalty": 1.0,
    "presence_penalty": 0.0,
    "frequency_penalty": 0.0,
    "max_tokens": 160,
    "cache_prompt": True,
}

CONDITIONS = {
    # Baseline LLM condition: the sampling temperature and top-k/top-p of the model card.
    "A_sampled": {"temperature": 0.7, "grammar": False},
    # Intervention 1: only the temperature changes.
    "B_greedy": {"temperature": 0.0, "grammar": False},
    # Intervention 2: only the decoding constraint changes.
    "C_grammar": {"temperature": 0.7, "grammar": True},
}

FULL_RUN = ("A_sampled", 1)  # covers all 399 turns; its 200 sampled turns are run 1


def sampling_for(condition: str, seed: int) -> dict:
    spec = CONDITIONS[condition]
    sampling = {**BASE_SAMPLING, "temperature": spec["temperature"], "seed": seed}
    if spec["grammar"]:
        sampling["grammar"] = build_grammar()
    return sampling


def run_plan() -> list[tuple[str, int, int]]:
    """(condition, run number, seed), interleaved so slow drift hits all conditions."""
    return [(condition, run, seed)
            for run, seed in enumerate(SEEDS, start=1)
            for condition in CONDITIONS]


def keys_for(condition: str, run: int, all_keys: list[str], sample_keys: list[str]) -> list[str]:
    """Turns of one run, in request order (shuffled by the run's seed).

    Shuffling gives each run a different prompt-cache history, as live traffic
    would; conditions sharing a run number see the 200 turns in the same order.
    """
    keys = sorted(all_keys if (condition, run) == FULL_RUN else sample_keys)
    random.Random(SEEDS[run - 1]).shuffle(keys)
    return keys


def planned_total(all_keys: list[str], sample_keys: list[str]) -> int:
    return sum(len(keys_for(c, r, all_keys, sample_keys)) for c, r, _ in run_plan())
