# Models: what exists, what fits, how to read a build

This file is for the mlx-vlm fallback. The Splash builds are in `assets/splash-models.json`.

State on 2026-12-14. Builds appear every week. Before you trust the table, refresh it with
`hf_candidates.py` (see "Refreshing" below).

## The families

| Family (`model_type`) | Model | Shape | Smallest usable MLX build |
|---|---|---|---|
| `qwen4_exp` | **Qwen3.8-Flash-Next** | MoE 177B, 512 experts / 10 active, 48 layers (12 full-attention, 2 KV heads × 256) | 39 GiB (Niwaki 113B pruned, 3-bit. The 99B build does not load.) |
| `qwen3_5` | **Qwen3.8-27B** | dense 27B, 64 layers (16 full-attention, 4 KV heads × 256) | 13 GiB (YoozLabs lean 4-bit) |
| `inkling2` | **Inkling-2-Small** | MoE, 48 layers, 8 KV heads × 128 | 181 GiB (Hygaard oQ2e) |
| `inkling2_loop` | **Inkling-2-Mini** | looped MoE, 24 layers (4 full KV, 20 with a 1024-token window) | 12.5 GiB (VisualInference 3-bit) |

"Qwen 3.8 Fast Next" in a user's words means Qwen3.8-Flash-Next. There is no Inkling 2 between
Mini and Small. Small needs a 256 GB Mac.

mlx-vlm at the pinned commit has all four model types (`install_runtime.sh` checks this).

## What the picker chooses, by RAM

From `pick_models.py --ram-gib N`, with the GPU cap raised to RAM minus the reserve. These are
starting points; `bench.py` sets the real context on the Mac.

| RAM | Qwen slot | Inkling slot |
|---|---|---|
| 24 GB | nothing fits with the 4 GiB headroom (cap 18 GiB); not recommended | same; Inkling-2-Mini 3-bit (12.5 GiB) only with the headroom cut, short context |
| 36 GB | Qwen3.8-27B lean 4-bit, 8-bit KV: 96k by the rule, 128k used in practice *(tested)* | Inkling-2-Mini 4-bit (VisualInference), 112k confirmed *(tested)* |
| 48 GB | Qwen3.8-27B 6-bit, 128k with 8-bit KV | Inkling-2-Mini 4-bit (VisualInference), 128k |
| 64 GB | Flash-Next Niwaki 141B (pruned, mixed 3/4-bit), 128k by the rule | Inkling-2-Mini 4-bit (VisualInference) |
| 96 GB | Flash-Next REAP-288 4-bit (pruned experts) | Inkling-2-Mini 4-bit (VisualInference) |
| 128 GB | Flash-Next 4-bit (TensorFold, full experts, folded norms): 80k confirmed *(tested)* | Inkling-2-Mini 4-bit (VisualInference), 128k *(tested)* |
| 192 GB | Flash-Next 6-bit (TensorFold, folded norms) | Inkling-2-Mini 4-bit (VisualInference) |
| 256 GB+ | Flash-Next 8-bit (TensorFold, folded norms) | Inkling-2-Small ~2-bit (Hygaard oQ2e) |

No Inkling-2-Mini 8-bit build loads in this setup: the ddalcu and pipenetwork 8-bit builds use
`model.language_model.*` key names, and the lmstudio-community "8-bit" build keeps its experts
in 4-bit NVFP4. The VisualInference build mixes 4-bit and 8-bit weights.

On 128 GB, the rule says 128k for Flash-Next 4-bit, but a cached turn 2 failed above ~88k. The
104 GiB of weights leave little free RAM, and mlx-vlm sizes the prompt-cache budget from free
RAM, not from the GPU cap. `bench.py --confirm 81920` passed. When the weights fill more than
70% of the cap, `pick_models.py` and `bench.py` say so, and `--confirm` decides the context.

On 48 GB, Flash-Next does not reach 64k context: the 99B Niwaki build leaves about 1.5 GiB for
KV. If the user wants Flash-Next there anyway, offer it with the context it really gets
(~24–32k) and say that pi will compact often.

## Choosing between builds

- **More bits beat fewer.** Full experts beat pruned ones at the same bits. A pruned 4-bit build
  (REAP, Niwaki) probably beats an unpruned 2-bit one. These are judgments, not benchmarks; the
  order in `assets/candidates.json` encodes them.
- **Prefer plain MLX affine quants** from well-used uploaders (mlx-community, lmstudio-community,
  TensorFold, nace-ai). `hf_candidates.py` prints the quant mode from config.json.
  - `affine N-bit` with no overrides: plain, safe.
  - `(+N per-layer overrides, mixed)`: mixed precision (oQ, OptiQ, lean, GPTQ requants). Loads
    in mlx-vlm. Quality depends on the recipe.
  - `nvfp4` / `modelopt`: other formats (MTPLX, NVFP4). Not tested with this setup; avoid unless
    the card says mlx-vlm runs it.
- **MTP builds** carry multi-token-prediction heads (~1–2 GiB more). mlx-vlm ignores them
  unless you set up speculative decoding, which this skill does not do.
- **Skip fine-tunes for the default.** Names with uncensored, abliterated, heretic, coder,
  distill, RP and similar are skipped by `hf_candidates.py` unless you pass `--all`. If the user
  asks for one, it can be added to `llm.json` like any other build.
- **Vision:** the Qwen3.8-27B builds from lmstudio-community and mlx-community keep the vision
  tower. YoozLabs lean is text only. All Inkling builds have vision. pi gets `input: [text, image]`
  for builds with `vision_config`.
- **Broken builds** (marked `broken` in candidates.json) do not load or do not work in this
  setup. `pick_models.py` lists them but never chooses them.
- **Folded norms** (marked `folded_norms`): the build stores Qwen4ExpRMSNorm weights as `1 + w`
  under mlx-vlm's key names, so mlx-vlm adds the 1 twice and the model writes noise. All
  TensorFold Flash-Next builds do this (2026-12-14). The REAP and Niwaki 113B/141B builds do not.
  `fix_folded_norms.py` finds and fixes it. Run it on every `qwen4_exp` download.
- **Tested builds** (marked `tested` in candidates.json) have passed tool calls, the prompt cache
  and a long-context run with this exact setup. Mention it when you offer one, because an untested
  build can fail the tool-call check (then fall back to the next one).

## Refreshing

```bash
S=skills/local-llm-pi/scripts     # inside the plugin
python3 $S/hf_candidates.py --search Qwen3.8-Flash-Next --search Niwaki-Flash-Next --model-type qwen4_exp
python3 $S/hf_candidates.py --search Qwen3.8-27B --model-type qwen3_5
python3 $S/hf_candidates.py --search Inkling-2-Small --search Inkling-2-Mini --model-type inkling2 --model-type inkling2_loop
python3 $S/pick_models.py --hw hw.json --refresh   # re-reads candidate sizes
```

If a new plain build appears that would rank above the chosen one, add it to a copy of
`candidates.json` at the right place in the list and pass `--candidates` to `pick_models.py`. Do
not edit the plugin's copy on the user's Mac.

A newer model family (say Qwen3.9) needs a new `families` entry: `pi_name`, `kb_per_token`
(unmeasured: copy the closest family and say so), `prefill_step`, `max_tokens`, sampling from the
card, and the effort levels from its template. Then measure it with `bench.py` like any other model.

## Sampling and thinking (from the model cards)

| | Thinking on | `off` (pi) | Effort values the template accepts |
|---|---|---|---|
| Qwen3.8 (27B, Flash-Next) | temp 1.0, top-p 0.95, top-k 20, min-p 0, presence 0 | temp 0.7, top-p 0.8, presence 1.5 | low, medium, xhigh (+ none) |
| Inkling 2 (Mini, Small) | temp 1.0, top-p 1.0, no top-k / min-p | same | none, minimal, low, medium, high, xhigh, max |

The Flash-Next card gives the same sampling as Qwen3.8-27B (checked 2026-12-14). Inkling-2-Small
is assumed equal to Mini. The Inkling-2-Mini card gives no sampling advice. Read the
card of the chosen repo (`https://huggingface.co/ORG/REPO`) and correct `llm.json` if it differs.
Always cap output tokens. Inkling can loop in its reasoning; max output is 16384 for Inkling and
32768 for Qwen.
