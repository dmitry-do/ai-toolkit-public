# Tuning: the worked example (M3 Pro, 36 GB, GPU cap 30 GiB)

These numbers come from the Mac the setup was built on. Use them to check that a new Mac's results
make sense, not as its settings.

## The memory model

```
peak(ctx) = intercept + slope x ctx + prompt-cache RAM cap
            ^ idle weights + fixed      ^ KV cache and attention    ^ APC_MEMORY_MAX_GB (2 GB = 1.86 GiB)
              prefill overhead            buffers that grow per token
rule:     peak(ctx) <= GPU cap - 4 GiB
```

- `bench.py` measures `slope` and `intercept` with the prompt cache off, at 8k and 64k tokens.
  It then runs a 16k prompt with the cache on. If that peak is above the line, it refits the slope
  through that point.
- The 4 GiB headroom covers pi, a browser, an editor, and measurement noise. The GPU cap already
  leaves 6 GiB for macOS (36 GB → 30720 MB).
- `pick_models.py` uses the same rule with fixed guesses (idle +0.5 GiB, transient 1.9 GiB, and the
  family's KB/token) to choose builds before anything is downloaded.

## Inkling-2-Mini 4-bit (VisualInference, 15.35 GiB of weights)

| | Value |
|---|---|
| Idle footprint | 15.21 GiB |
| Slope, cache off (8k → 64k) | 60.7 KB/token, intercept 17.41 GiB (8k: 17.86 GiB, 64k: 21.24 GiB). 4k → 16k gave 55–60; with the cache on, 136 (the APC RAM tier, see gotchas) |
| Recommended context | 112k (projected 25.9 GiB incl. 1.9 GiB cache) |
| `--confirm 114688` | measured 25.63 GiB at 112k: **confirmed**. 96k had been chosen earlier from one long run (89 KB/token incl. the cache): safe but too cautious |
| Other long runs, cache on | 22.33 GiB at 49k; 22.62 GiB at 62k |
| Prefill | ~230 tok/s at 8k, ~178 averaged to 64k, ~143 averaged to 112k (821 s cold) |
| Decode | ~22 tok/s at 8k, ~13 at 64k, ~9.5 at 112k |
| Prompt cache | turn 2 reused 48,990 of 48,991 tokens at 49k; first token after 1.8 s (cold: 284 s) |
| Cold 90k prompt | ~12 min, so it hit mlx-vlm's 600 s timeout before `MLX_VLM_TOKEN_QUEUE_TIMEOUT` was raised |

## Qwen3.8-27B lean 4-bit (YoozLabs, 13.08 GiB of weights, text only)

| | Value |
|---|---|
| Idle footprint | 13.62 GiB |
| KV growth, single long run, cache on | 16-bit KV: ~99 KB/token (22.7 GiB at 53.5k; 128k projected ~30 GiB, at the cap). 8-bit KV: ~65 KB/token |
| 8-bit KV peak measured | 25.2 GiB at 111.6k, so 128k projects to ~26.2 GiB |
| Without the MLX pool cap | 25.3 GiB at 50k even with 16-bit KV (freed buffers piling up) |
| `bench.py` 2026-12-14 (8-bit KV) | idle 13.62 GiB; 8k → 16.32 GiB, 64k → 21.32 GiB (cache off): 86 KB/token, intercept 15.65 → recommends 96k (128k projects to 28.3 GiB). A 4k→16k fit read 127 KB/token. Cache check at 16k: 16,347 of 16,348 reused, 1.9 s. |
| Chosen | 128k context with `--kv-bits 8` (uniform, group 64, quantized from token 5000 on). Answers stayed correct; the lean card's 20/20 eval was also run at q8 KV. |
| Prefill | ~74–76 tok/s short, ~63 at 53k, ~50 at 111k |
| Decode | ~8.5 tok/s short, ~7 at 53k, ~3.2 at 111k |
| Prompt cache | works with 8-bit KV: turn 2 had 111,562 of 111,635 tokens cached. A cold 111k prompt took 37 min; the next turn 17.6 s. |

## Settings that were tried and kept

| Setting | Value | Why |
|---|---|---|
| Prefill step | Inkling 256, Qwen 512 | Inkling's card: 256 keeps the peak near the weights. Qwen lean card: 2048 costs up to 10 GiB more at 131k with no speed gain. |
| MLX buffer-pool cap | 2 GiB (`mlx_cache_gb`) | Saved ~2.6 GiB at 50k on Qwen. |
| Prompt cache | on, 2 GB RAM, 20 GB disk | 2k-token turns went from 10 s to 1.5 s. |
| Token-queue timeout | 3600 s | Above the longest cold prefill (Qwen 111k: 37 min). |
| pi thinking default | `minimal` | The lowest level that still thinks; `off` sends `none`. |
| Max output | Inkling 16384, Qwen 32768 | Inkling can loop in reasoning; always cap. |

## Reading a new Mac's results

- **Slope much higher than the family figure:** check that the cache was off in phase A (the log
  line `start KEY` and `APC_ENABLED=0`). Check also that no other app holds GPU memory.
- **Prefill rate:** scales with GPU cores and memory bandwidth. A Max chip should prefill roughly
  2× an M3 Pro (14 GPU cores), and an Ultra about 4×. Decode scales with bandwidth ÷ bytes read per
  token. MoE models read only their active experts per token, so Flash-Next (10 of 512 experts
  active) decodes far faster than its size suggests.
- **Cold prefill at full context:** context ÷ prefill rate at long range. Set `token_queue_timeout`
  above 1.5 × that. Tell the user how long a first prompt at full context takes. Later turns reuse
  the cache.
