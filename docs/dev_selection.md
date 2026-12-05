# How the model and prompt were chosen (dev only)

All runs: greedy decoding, one sequential slot, GTX 1650 Ti, hotel-only dev split
(61 dialogues, 313 turns). Raw outputs are in `results/dev_selection/`. The test
split was not used.

| # | model (quant) | prompt | dev turns | JGA | mean slot acc. | parse fails | turns/min |
|---|---|---|---|---|---|---|---|
| 1 | Qwen2.5-1.5B Q4_K_M | v1: instructions + one example | all 313 | 12.1% | 68.9% | 5 | 95 |
| 2 | Qwen2.5-1.5B Q4_K_M | v2: stricter "omit" rules, 3 inline examples | all 313 | 18.2% | 73.8% | 3 | 127 |
| 3 | Qwen2.5-1.5B Q4_K_M | v3 ("long"): carry-over rule, revised examples | all 313 | 17.9% | 76.9% | 1 | 91 |
| 4 | Qwen2.5-1.5B Q4_K_M | v3 | every 2nd (157) | 16.6% | 77.1% | 1 | 87 |
| 5 | **Qwen2.5-1.5B Q4_K_M** | **"shots": short rules + 5 examples as chat turns** | every 2nd (157) | **19.1%** | 76.3% | 3 | **91** |
| 6 | Qwen2.5-1.5B Q4_K_M | "nullable": shots, all ten keys with null | every 2nd (157) | 17.8% | 76.4% | 3 | 54 |
| 7 | Qwen2.5-1.5B Q8_0 | v3 | every 2nd (157) | 19.1% | 74.6% | 2 | 72 |
| 8 | Qwen2.5-1.5B Q8_0 | shots | every 2nd (157) | 16.6% | 75.2% | 5 | 74 |
| 9 | Phi-3-mini-4k Q4 (MIT) | v3 | random 40 | 15.0% | not recorded | 3 | 8 |

**Chosen: row 5**, the frozen prompt in `travolgo/prompt.py` (messages verified
byte-identical to the measured variant). Rows 5 and 7 tie on joint goal accuracy;
row 5 is faster and has fewer gold-absent fills (198 against 289). On 157 turns
from 61 dialogues, the 16.6 to 19.1% spread among Qwen rows is noise: this
selection shows that no prompt or quantisation tried here fixes the model, not
that row 5 is better than the others.

Not evaluated: Qwen3-4B (the llama.cpp release that runs on this driver predates
the architecture); Granite 3.3 2B (download interrupted, then model search was
stopped); Qwen2.5-3B (non-commercial research licence). Rows 1 to 3 used earlier
prompt texts; v3 and the later variants can be re-run with
`scripts/dev_prompt_variants.py`.

For scale, the rules baseline scores 60.4% joint goal accuracy and 93.7% mean
slot accuracy on all 313 dev turns. Its rules were tuned on dev, so that figure is
optimistic; on the 3,464 hotel-only train turns it scores 46.3% and 91.4%
(also used while writing rules).

## Runtime notes

| attempt | outcome |
|---|---|
| llama.cpp b13002, CUDA 12.4 build | `CUDA error: invalid device function` (driver 531.68 supports CUDA 12.1) |
| llama.cpp b13002, Vulkan build | device listing hung until the NVIDIA ICD was forced; first inference then timed out |
| **llama.cpp b5046, CUDA 11.7 build** | works, all layers on the GPU. The very first launch of a freshly unpacked binary once hung for over a minute and worked on retry |
