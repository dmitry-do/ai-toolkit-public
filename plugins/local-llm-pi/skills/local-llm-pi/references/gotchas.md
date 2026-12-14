# Gotchas

Each item cost time once. The scripts already handle most of them; this list says why they do
what they do, so you can recognize the failure if it shows up in a new form.

## Downloads

- **`hf download` can exit 0 and leave 0-byte shards.** Always compare sizes with the HF tree API.
  `download.sh` does that and re-fetches bad files. If you download any other way, run
  `verify_download.py ORG/REPO DIR`.
- **`hf download --include "a" "b"`** treats `b` as a positional filename and drops the filter.
  To fetch named files, pass them as positional arguments.
- Unauthenticated downloads are rate-limited. Suggest `hf auth login` (the user types it with `! `)
  before a 100+ GB download.
- **Repo names lie about size.** `neopolita/Niwaki-Flash-Next-15GB-v5.0-mlx` has 27.5 GiB of
  weights. Trust the tree API (`hf_candidates.py`), not the name.

## Builds that load but do not work

- **Folded norms make Flash-Next write noise.** Qwen4ExpRMSNorm computes `y * (1 + w)`. mlx-vlm
  keeps `w` under its own key names (`language_model.*`) and adds the 1 itself. It subtracts 1 only
  for checkpoints in mlx-lm's layout (`model.layers.*`). The TensorFold Flash-Next builds use
  mlx-vlm's key names but store `1 + w`. Compared with Qwen's BF16 weights, each of these was
  exactly 1.0 higher: `q_norm`, `k_norm`, `q_layernorm`, `k_layernorm`, `hc_norm`, `norm_key`,
  `norm_query`, `norm_conv`. `linear_attn.norm` is not folded. The model then loaded, used the expected
  memory and speed, and answered "17 × 3" with `&...` or empty text, even at temperature 0.
  `fix_folded_norms.py` finds this from the norm means and writes a small correction file.
  `bench.py` starts with a sanity question, so a build like this stops the run in a minute.
- **A stale prompt cache looks like a broken model.** The APC folder name holds the model path and
  a settings hash, not the weights. After the norm fix, pi's 8k system prompt still came from the
  disk cache. That KV was computed with the broken weights, so the model read the prompt as
  "encoding-corrupted text". After any change to the weights, stop the server and delete the model's folder in
  `LLM_HOME/cache/apc/` (`fix_folded_norms.py --apc-dir` does it).
- **`model.language_model.*` key names do not load.** mlx-vlm (502f350f and upstream main,
  2026-12-14) reads `language_model.model.*` and the raw `model.llm.*` names only. The ddalcu,
  pipenetwork and mlx-community Inkling-2-Mini builds fail with "Received 1559 parameters not in
  model". Check a build's names in `model.safetensors.index.json` before a long download.
- **A failed load leaves a healthy server.** mlx-vlm keeps answering `/health` with
  `model_ready: false` and the error in `preload_failures`. `llm-server.sh` now prints that error
  and stops the server, so it no longer waits 600 s.

## mlx-vlm server

- **Prompt caching (APC) is off by default.** Without `APC_ENABLED=1` every pi turn re-prefills
  the whole conversation (`cached_tokens=0`). It works with `--kv-bits 8`.
- **The APC disk cap is per folder, not in total.** mlx-vlm keeps one cache folder per model and
  settings combination (for example `--kv-bits 8` and 16-bit KV get separate folders), and each
  folder may grow to `APC_DISK_MAX_GB`. On the 36 GB Mac, `~/.cache/mlx-vlm/apc` reached 55 GB with
  three folders. The setup keeps the cache in `LLM_HOME/cache/apc` and counts 20 GB per model.
  After changing a model's server args, delete the old folder (the name holds the model path and a
  settings hash; the newest folder per model is the live one).
- **The APC RAM tier inflates short memory benchmarks.** It keeps a copy of each prompt's KV, up to
  `APC_MEMORY_MAX_GB`. With APC on, Inkling's slope from 4k to 16k read 136 KB/token. With APC off,
  it read 55–60. `bench.py` measures with APC off and adds the APC cap as a constant.
- **Short benchmarks overstate memory growth.** Some things fill once and then stop growing:
  MLX's buffer pool (up to its 2 GiB cap) and, with `--kv-bits 8`, the first 5000 KV tokens, which
  stay in 16-bit. A 4k→16k slope for Qwen 27B with 8-bit KV read 127 KB/token. Long runs showed
  65–74. `bench.py` therefore fits between 8k and 64k.
- **No MLX buffer-pool cap.** Freed buffers piled up by several GiB during long prefills
  (2.6 GiB saved at 50k on Qwen). `mlx_vlm_server.py` calls `mx.set_cache_limit` (2 GiB default)
  before it starts the server.
- **The default APC memory reserve is 1/10 of the GPU working set.** That is 3 GiB on 36 GB but
  12 GiB on a 120 GiB cap. Next to 104 GiB of Flash-Next weights, every cached turn then failed with
  `APCAdmissionError: The request cannot fit the APC prefill memory budget even alone`, and
  `bench.py` reported `cached_tokens 0`. `llm-server.sh` sets `APC_MEMORY_RESERVE_GB` from
  `llm.json` `apc.reserve_gb`, which `llm_config.py init` sets to min(4, cap/10).
- **With large weights, free RAM limits cached turns before the GPU cap does.** mlx-vlm takes the
  smaller of two numbers for the prompt-cache budget: the cap minus active memory, and the free
  RAM plus MLX's cache. A cached turn also needs room to restore its prefix. On 128 GB with 104 GiB of weights,
  a cold 121k prompt worked. A cached turn 2 failed at 90k and worked at 82k. The footprint line
  projected 120k. `bench.py --confirm N` now runs that cached turn 2. Other open
  apps lower the limit.
- **600 s token-queue timeout.** mlx-vlm drops a request when no token arrives for 600 s. A cold
  90k prefill takes ~12 min on an M3 Pro, so it failed with HTTP 500. `llm.json`
  `token_queue_timeout` sets `MLX_VLM_TOKEN_QUEUE_TIMEOUT` (default 3600). `bench.py` suggests a
  value from the measured prefill rate.
- **`top_k` defaults to 0 in mlx-vlm.** If the model card wants top-k (Qwen: 20), pi must send it.
  It is in `samplingParams`.
- **`--max-tokens` on the server is only a default.** The request's `max_tokens` (pi's `maxTokens`)
  wins.
- **`--max-kv-size` does nothing for Inkling.** The model builds its own cache.
- **Thinking effort values are per template.** Qwen3.8 accepts `reasoning_effort`
  low | medium | xhigh (and `none`). Other values raise an error inside the template, so pi's
  `thinkingLevelMap` must map onto those. `llm_config.py detect-thinking` reads the list from the
  template. Inkling's template declares no list, but accepts none | minimal | low | medium | high |
  xhigh | max.
- **The Neywa-Labs fork is no longer needed.** Commit `502f350f` is now upstream main
  (Blaizzy/mlx-vlm). The Inkling tool parser (PR 2783) and the malformed-call fix (PR 2786) are in
  upstream since v0.8.1. `assets/requirements-vlm.txt` pins upstream at that commit.

## pi

- **`pi` on PATH can be a wrapper.** `llm_config.py init` sets `pi_bin` to `which pi`. On one Mac
  that was an older launcher that started another model server first. Set `pi_bin` to the plain
  pi binary (or a script that only runs it) with `llm_config.py set pi_bin`.

- **`pi -p` without a TTY waits on stdin.** Use `</dev/null` in scripts.
- The launcher reads its menu answer from `/dev/tty`, so it works inside `$(...)` and pipes. With
  no terminal at all, it loads the default model.
- To test against another models.json without touching the real one, set
  `PI_CODING_AGENT_DIR=/some/dir`.
- `pi install|update|config|auth|mcp|list`, `--help` and `--version`, and any explicit
  `--model`/`--provider` go straight to plain pi. `command pi` always runs plain pi.

## Memory

- **Measure with `footprint -p PID -f bytes`** (`phys_footprint_peak`), not RSS. RSS does not
  show GPU allocations.
- **Only one model at a time.** On 36 GB, two ~15 GB models do not fit. The launcher reuses
  whatever is loaded and says so. To switch, exit all pi sessions or run `llm-server.sh stop`.
- **Other model apps hold memory too.** The launcher warns if the MLX-Serve app (:11234) has a
  model loaded. LM Studio and Ollama can also hold one. Check Activity Monitor if numbers look off.
- **The GPU cap is `iogpu.wired_limit_mb`.** 0 means the macOS default, about 2/3–3/4 of RAM.
  Raising it needs sudo and does not survive a reboot without the LaunchDaemon (`gpu_limit.sh`).
  Leave at least 6 GiB for macOS.

## Other runtimes (why this skill uses mlx-vlm)

- MLX-Serve 26.12.4 could not load Inkling (`PluginLoadFailed`). Its Qwen support worked.
- unsloth's Inkling GGUF in old caches is a stale revision (arch `inkling2`, 48 blocks). llama.cpp
  fails on it with `blk.24.attn_q.weight not found`. That is probably why LM Studio printed
  gibberish.
- mlx-lm has no Inkling tool-call parser. Claude Code on Inkling needed a proxy for that reason.
  mlx-vlm returns OpenAI `tool_calls` and `reasoning_content` directly.
