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
- 2026-12-05T10:54:43Z START session: 0/3199 already saved; model=qwen2.5-1.5b-instruct-q4_k_m.gguf runtime=llama.cpp b5046 cuda-cu11.7 parallel=1 host=Windows
- 2026-12-05T10:54:43Z run A_sampled-run1-seed101-6d79cb8123aa76de: 399 turns to do
- 2026-12-05T10:59:43Z HEARTBEAT 387/3199 saved; session throughput 77.4/min; median latency since last beat 0.77s; ETA 36.4 min (estimate); current A_sampled-run1-seed101-6d79cb8123aa76de
- 2026-12-05T10:59:52Z run A_sampled-run1-seed101-6d79cb8123aa76de complete: 399 new in 310s (measured), parse failures 12; overall 399/3199
- 2026-12-05T10:59:52Z run B_greedy-run1-seed101-ab6bad66350c5ca5: 200 turns to do
- 2026-12-05T11:02:26Z run B_greedy-run1-seed101-ab6bad66350c5ca5 complete: 200 new in 154s (measured), parse failures 8; overall 599/3199
- 2026-12-05T11:02:26Z run C_grammar-run1-seed101-f1e861bc592ddcb1: 200 turns to do
- 2026-12-05T11:04:43Z HEARTBEAT 777/3199 saved; session throughput 77.6/min; median latency since last beat 0.75s; ETA 31.2 min (estimate); current C_grammar-run1-seed101-f1e861bc592ddcb1
- 2026-12-05T11:05:02Z run C_grammar-run1-seed101-f1e861bc592ddcb1 complete: 200 new in 156s (measured), parse failures 0; overall 799/3199
- 2026-12-05T11:05:02Z run A_sampled-run2-seed202-9a93360eac05e5fb: 200 turns to do
- 2026-12-05T11:07:33Z run A_sampled-run2-seed202-9a93360eac05e5fb complete: 200 new in 151s (measured), parse failures 6; overall 999/3199
- 2026-12-05T11:07:33Z run B_greedy-run2-seed202-86d3f67998684a1a: 200 turns to do
- 2026-12-05T11:09:44Z HEARTBEAT 1174/3199 saved; session throughput 78.2/min; median latency since last beat 0.73s; ETA 25.9 min (estimate); current B_greedy-run2-seed202-86d3f67998684a1a
- 2026-12-05T11:10:06Z run B_greedy-run2-seed202-86d3f67998684a1a complete: 200 new in 153s (measured), parse failures 8; overall 1199/3199
- 2026-12-05T11:10:06Z run C_grammar-run2-seed202-986efb3b3fbbed83: 200 turns to do
- 2026-12-05T11:12:40Z run C_grammar-run2-seed202-986efb3b3fbbed83 complete: 200 new in 155s (measured), parse failures 0; overall 1399/3199
- 2026-12-05T11:12:40Z run A_sampled-run3-seed303-95890e50f2303cb0: 200 turns to do
- 2026-12-05T11:14:44Z HEARTBEAT 1564/3199 saved; session throughput 78.1/min; median latency since last beat 0.73s; ETA 20.9 min (estimate); current A_sampled-run3-seed303-95890e50f2303cb0
- 2026-12-05T11:15:11Z run A_sampled-run3-seed303-95890e50f2303cb0 complete: 200 new in 151s (measured), parse failures 7; overall 1599/3199
- 2026-12-05T11:15:11Z run B_greedy-run3-seed303-8ffb52c1e8e2e44e: 200 turns to do
- 2026-12-05T11:17:43Z run B_greedy-run3-seed303-8ffb52c1e8e2e44e complete: 200 new in 151s (measured), parse failures 8; overall 1799/3199
- 2026-12-05T11:17:43Z run C_grammar-run3-seed303-69629cc8822a61b5: 200 turns to do
- 2026-12-05T11:19:45Z HEARTBEAT 1959/3199 saved; session throughput 78.3/min; median latency since last beat 0.73s; ETA 15.8 min (estimate); current C_grammar-run3-seed303-69629cc8822a61b5
- 2026-12-05T11:20:17Z run C_grammar-run3-seed303-69629cc8822a61b5 complete: 200 new in 154s (measured), parse failures 0; overall 1999/3199
- 2026-12-05T11:20:17Z run A_sampled-run4-seed404-2e890b2cc41f22d4: 200 turns to do
- 2026-12-05T11:22:47Z run A_sampled-run4-seed404-2e890b2cc41f22d4 complete: 200 new in 150s (measured), parse failures 7; overall 2199/3199
- 2026-12-05T11:22:47Z run B_greedy-run4-seed404-8b6f6be4c44cec16: 200 turns to do
- 2026-12-05T11:24:45Z HEARTBEAT 2355/3199 saved; session throughput 78.4/min; median latency since last beat 0.72s; ETA 10.8 min (estimate); current B_greedy-run4-seed404-8b6f6be4c44cec16
- 2026-12-05T11:25:18Z run B_greedy-run4-seed404-8b6f6be4c44cec16 complete: 200 new in 152s (measured), parse failures 8; overall 2399/3199
- 2026-12-05T11:25:18Z run C_grammar-run4-seed404-5f416f18dbfec1a5: 200 turns to do
- 2026-12-05T11:27:50Z run C_grammar-run4-seed404-5f416f18dbfec1a5 complete: 200 new in 151s (measured), parse failures 0; overall 2599/3199
- 2026-12-05T11:27:50Z run A_sampled-run5-seed505-f7570e130cb99963: 200 turns to do
- 2026-12-05T11:29:45Z HEARTBEAT 2746/3199 saved; session throughput 78.4/min; median latency since last beat 0.73s; ETA 5.8 min (estimate); current A_sampled-run5-seed505-f7570e130cb99963
- 2026-12-05T11:30:24Z run A_sampled-run5-seed505-f7570e130cb99963 complete: 200 new in 154s (measured), parse failures 9; overall 2799/3199
- 2026-12-05T11:30:24Z run B_greedy-run5-seed505-125a8504ec6ebe67: 200 turns to do
- 2026-12-05T11:33:00Z run B_greedy-run5-seed505-125a8504ec6ebe67 complete: 200 new in 156s (measured), parse failures 8; overall 2999/3199
- 2026-12-05T11:33:00Z run C_grammar-run5-seed505-636a80bfd9e50e1a: 200 turns to do
- 2026-12-05T11:34:46Z HEARTBEAT 3133/3199 saved; session throughput 78.2/min; median latency since last beat 0.76s; ETA 0.8 min (estimate); current C_grammar-run5-seed505-636a80bfd9e50e1a
- 2026-12-05T11:35:39Z run C_grammar-run5-seed505-636a80bfd9e50e1a complete: 200 new in 159s (measured), parse failures 0; overall 3199/3199
- 2026-12-05T11:35:39Z END session: 3199 new predictions in 40.9 min (measured); 3199/3199 saved

## Post-run checkpoint: report and review (2026-12-05T11:44:44Z)

- All 3,199 predictions replay from results/predictions/; report/report.pdf built (3 pages) and pages inspected as rendered images.
- Independent review sub-agent recomputed the headline figures with its own scoring loop (using the repo normaliser) and reported text and claim errors. Fixed: rules carried-drop attribution, one dialogue example, missing condition-A fill row, regression-check and flag wording, README rerun notes.
- Added after review: replay now compares model, runtime, server arguments and grammar pins; a test pins the rendered test requests (identical to freeze commit 8775065); replay refuses an audit sample that does not match the predictions.
- Audit item 33 relabelled unsupported to debatable for consistency (now 44 / 13 / 3); recorded in docs/audit_protocol.md. No prediction was changed or re-run.
- Clean-clone check (2026-12-05T11:47:10Z, commit 8678b80, new venv, same machine): 189 tests passed; replay matched; report rebuilt with no file change; prepare_data.py reproduced data/ from the pinned upstream files; preflight and the first 20 requests of A_sampled run 1 ran from the clone with the fetched runtime, with the same config hash and 20/20 raw outputs identical to the published ones. Those 20 calls are a setup check and are not counted in the 3,199.
