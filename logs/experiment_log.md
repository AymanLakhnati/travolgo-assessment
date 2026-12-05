# Experiment log

Times are UTC. "measured" values come from clocks on the host; every ETA is an estimate.
Host: Windows 11, Ryzen 5 4600H, 16 GB RAM, GTX 1650 Ti 4 GB (driver 531.68, CUDA 12.1).

## Setup checkpoints (before any LLM test prediction)

- llama.cpp b13002 CUDA 12.4 fails on this GPU/driver ("invalid device function"); Vulkan build of the same tag hung on first inference. Using official release b5046, CUDA 11.7 build.
- b5046 predates the qwen3 architecture, so Qwen3-4B (downloaded) could not be used. Phi-3-mini ran at 8 turns/min on 40 dev turns. Granite download was interrupted and it was not evaluated.
- Frozen: Qwen2.5-1.5B-Instruct Q4_K_M with chat-turn few-shot prompt (dev evidence in results/dev_selection/).
- Pinned runtime re-downloaded into an empty directory with scripts/fetch_runtime.py; all checksums verified.
- The rules baseline was executed once on test before the freeze commit; no test score had been computed.

## Runner

- 2026-12-05T10:54:10Z preflight (dev only): {"utc": "2026-12-05T10:54:10Z", "dev_turns": 8, "same_seed_identical": 8, "different_seed_identical": 4, "greedy_different_seed_identical": 8, "grammar_parsed": 8, "grammar_compact": 8, "grammar_example": "{\"area\":\"north\",\"pricerange\":\"moderate\",\"internet\":\"yes\"}"}
