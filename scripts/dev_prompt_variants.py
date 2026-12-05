"""Development-only comparison of prompt formats on a fixed subset of dev turns.

    python scripts/dev_prompt_variants.py --server-dir <llama.cpp dir> --model <gguf> \
        --out <directory> --variants long,shots,nullable --stride 2

It never reads the test split. Results of the runs that chose the final prompt
are recorded in docs/dev_selection.md.
"""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from travolgo import prompt as P  # noqa: E402
from travolgo.data import read_jsonl  # noqa: E402
from travolgo.llm import LlamaServer, append_row  # noqa: E402
from travolgo.score import evaluate  # noqa: E402

LONG_PROMPT = """You track a guest's hotel booking constraints in a dialogue between USER and ASSISTANT.
Reply with one compact JSON object holding ALL constraints established anywhere in the dialogue up to the latest USER turn. No other text.

Allowed keys and values:
"area": "centre", "north", "south", "east" or "west"
"pricerange": "cheap", "moderate" or "expensive"
"type": "hotel" or "guesthouse"
"stars": "0" to "5"
"parking": "yes" or "no"
"internet": "yes" or "no"
"name": name of the specific hotel the user asked for or accepted
"bookday": weekday the stay starts, lowercase
"bookpeople": number of people, digits as a string
"bookstay": number of nights, digits as a string

Rules:
- Go through every USER turn from the first to the last. Keep each constraint the user gave in an earlier turn, and add the new ones. A later change replaces the earlier value.
- Add a key only when the user expressed it. Omit all other keys. Never write "none", "any" or a guess.
- "dontcare" is only for a key the user explicitly says does not matter.
- Wanting, or asking whether a place has, free parking or free wifi means "yes".
- "type" is "guesthouse" when the user wants a guesthouse, and "hotel" when the user asks for a hotel.
- Details the ASSISTANT offers count only if the user accepts them. If the user books an offered place, add its name.

Example 1
USER: Hi, I need somewhere to stay in the north.
Answer: {"area":"north"}

Example 2
USER: Is there a cheap guesthouse with free wifi?
ASSISTANT: Yes, several. Any preference on the area or star rating?
USER: The area does not matter, but it should have 4 stars.
Answer: {"area":"dontcare","pricerange":"cheap","type":"guesthouse","stars":"4","internet":"yes"}

Example 3
USER: I am after an expensive place in the west with parking.
ASSISTANT: The Maple Lodge matches. It also has wifi. Shall I book it?
USER: Yes please, for two of us, three nights from Friday.
Answer: {"area":"west","pricerange":"expensive","parking":"yes","name":"maple lodge","bookday":"friday","bookpeople":"2","bookstay":"3"}"""

KEYS = ["area", "pricerange", "type", "stars", "parking", "internet", "name", "bookday", "bookpeople", "bookstay"]


def long_prompt(history: list[dict]) -> list[dict]:
    return [{"role": "system", "content": LONG_PROMPT},
            {"role": "user", "content": P.USER_TEMPLATE.format(dialogue=P.render_dialogue(history))}]


def nullable_answer(answer: str) -> str:
    data = json.loads(answer)
    return json.dumps({key: data.get(key) for key in KEYS}, separators=(",", ":"))


def nullable(history: list[dict]) -> list[dict]:
    """Few-shot, but every key is always written, with null for absent."""
    system = P.SYSTEM_PROMPT.replace(
        "Include a key only if the user asked for it or accepted it, in this turn or any earlier turn. Omit everything else.",
        "Always output all ten keys in this order. Use null unless the user asked for it or accepted it, in this turn or any earlier turn.",
    )
    messages = P.build_messages(history)
    messages[0] = {"role": "system", "content": system}
    for message in messages:
        if message["role"] == "assistant":
            message["content"] = nullable_answer(message["content"])
    return messages


# "shots" is the frozen prompt in travolgo/prompt.py.
VARIANTS = {"long": long_prompt, "shots": P.build_messages, "nullable": nullable}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-dir", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--variants", default="shots")
    parser.add_argument("--stride", type=int, default=2, help="use every Nth dev turn")
    parser.add_argument("--port", type=int, default=8141)
    args = parser.parse_args()

    turns = read_jsonl(ROOT / "data" / "eval" / "dev_hotel.jsonl")[:: args.stride]
    sampling = {"temperature": 0.0, "top_k": 20, "top_p": 0.8, "min_p": 0.0, "seed": 101,
                "max_tokens": 160, "cache_prompt": True}
    args.out.mkdir(parents=True, exist_ok=True)
    server_args = ["-ngl", "99", "-c", "4096", "--parallel", "1"]
    with LlamaServer(args.server_dir, args.model, server_args, args.port, args.out / "server.log") as server:
        for name in args.variants.split(","):
            started = time.time()
            preds = {}
            target = args.out / f"{name}.jsonl"
            target.unlink(missing_ok=True)
            for turn in turns:
                reply = server.chat(VARIANTS[name](turn["history"]), sampling)
                raw = reply["choices"][0]["message"]["content"]
                preds[turn["key"]] = P.parse_output(raw)
                append_row(target, {"key": turn["key"], "raw": raw, "parsed": preds[turn["key"]]})
            metrics = evaluate(turns, preds)
            totals = {kind: sum(v[kind] for v in metrics["per_slot"].values())
                      for kind in ("false_fill", "missed", "wrong_value")}
            seconds = time.time() - started
            print(json.dumps({"variant": name, "model": Path(args.model).name, "n": len(turns),
                              "jga": round(metrics["jga"], 4),
                              "mean_slot_accuracy": round(metrics["mean_slot_accuracy"], 4),
                              "parse_failures": metrics["parse_failures"], **totals,
                              "turns_per_min": round(len(turns) / seconds * 60, 1)}), flush=True)


if __name__ == "__main__":
    main()
