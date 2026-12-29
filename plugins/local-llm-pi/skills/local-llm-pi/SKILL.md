---
name: local-llm-pi
description: Set up local LLMs for the pi coding agent on an Apple Silicon Mac. Installs Qwen4-35B-A3B on Splash by default and falls back to mlx-vlm when the Mac can't run Splash. Also suggests Mistral-5-Nano, Qwen3.8 (Flash-Next or 27B), Muse-Glimmer-1.5-30B and Inkling 2 where they fit, downloads the best MLX build of each one the user picks, and tunes context and settings from measurements on that Mac. It can also add a sushi pack (DeepSeek-V4.1-Flash). It wires pi through a launcher that asks which model to load, and proves that tool calls, images and cache hits work. Use it when the user wants to run Qwen, Muse, Mistral, NemoChonk, Inkling, DeepSeek or another local model with pi, add a model, switch the engine, set up or re-tune local LLMs on a new Mac, "make pi work offline", or asks which local model fits their Mac or how good local models are, even if they do not name mlx-vlm, Splash or this skill.
---

# Local LLMs for pi on a Mac

This skill sets up local models for pi on any Apple Silicon Mac. The default is **Qwen4-35B-A3B on Splash**.
There are three engines, and one menu for all of them:

| Engine | Models | Needs |
|---|---|---|
| **Splash** (default) | Qwen4, Mistral-5-Nano, Qwen3.8-Flash-Next, Muse-Glimmer, Inkling 2 | M3 or newer, macOS 26.4 |
| **mlx-vlm** (fallback) | the same without Mistral, plus Qwen3.8-27B | any Apple Silicon Mac |
| sushi | DeepSeek-V4.1-Flash and other STQ packs | macOS 26.2 |

**Use the mlx-vlm fallback only when one of these is true**, and tell the user which one:

- `splash_models.py suggest` exits with 3: the chip or macOS is too old for Splash. If only macOS is too old,
  offer the update first.
- The user doesn't want Splash (it comes from a third-party Homebrew tap).
- Splash doesn't start, or a model fails its checks on it, and "Splash" in `references/gotchas.md` doesn't fix it.

The engine is set per model, so one Mac can use both.

```
pi (zsh function) -> LLM_HOME/bin/pi-local.sh  --menu-->  llm-server.sh start KEY
                                                           -> splash serve on 127.0.0.1:8092
                                                              (or mlx_vlm.server, or sushi serve)
pi --provider mlx-local --model <pi_name>   <-- ~/.pi/agent/models.json (generated from llm.json)
```

One file, `LLM_HOME/llm.json`, describes the models: engine, path, pi name, server args, context, sampling and
effort levels. Every script reads it. Only one model is loaded at a time. The launcher reuses whatever is
loaded, and the last pi session to exit stops the server.

This Mac's numbers come from measuring this Mac: the lists only say where to start, and the measured peak decides.

Scripts are in `scripts/` next to this file, referred to below as `$S` (set it:
`S=<this skill's folder>/scripts`). They need zsh, curl, jq and a Python 3.9+ (macOS's
`/usr/bin/python3` works; on a fresh Mac it needs the Xcode Command Line Tools, which Homebrew
installs anyway). Read `references/gotchas.md` before you debug anything. Read `references/results.md` when the
user asks which model is better, or how they compare with Claude. For the fallback, read `references/models.md`
when you choose builds, and `references/tuning.md` for the worked example with all the numbers.

This skill needs a terminal on the Mac (Claude Code). Without a shell (claude.ai), explain the
plan from `assets/splash-models.json` and `references/results.md` and stop. Downloads, sudo and benchmarks
cannot be done from there.

## Ground rules

- **Ask before anything outward or hard to undo:** Homebrew installs, downloads (tens to hundreds
  of GB), editing `~/.zshrc` (show the diff), and replacing `~/.pi/agent/models.json` (the
  script backs it up, but say so).
- **Never run sudo.** Print the commands (`gpu_limit.sh` does). The user runs them by typing `! `
  in front of each one.
- **Long jobs run in the background** (downloads, `bench.py`). Tell the user how long to expect
  (size ÷ download speed; context ÷ prefill rate), and keep working or wait for the notification.
  Do not poll in a loop.
- **Stop pi sessions before benchmarks.** `bench.py` and `menu_test.sh` start and stop the server
  themselves.

## Steps

### 1. Ask what Mac this is, then measure it

Ask the user which Mac this is (chip, RAM) and how much disk they will give to models. Qwen4
8-bit is 56 GiB. Also ask where to install. Defaults: `LLM_HOME=~/local-llm`, models
in `~/local-llm/models/<org>/<repo>`. Then check their answer against the machine:

```bash
mkdir -p ~/local-llm/setup
$S/detect_hw.sh ~/local-llm > ~/local-llm/setup/hw.json && cat ~/local-llm/setup/hw.json
```

If the answer and the detection differ, trust the detection and say so. If the skill runs on a
different Mac than the one being planned for (the user only wants a plan), use
`splash_models.py suggest --ram-gib N` and stop after step 3.

Not Apple Silicon (`arch` is not arm64): stop. MLX needs Apple Silicon.

### 2. GPU memory cap

`wired_limit_mb` 0 means the macOS default, about 2/3–3/4 of RAM. The setup was tuned with the cap
raised to RAM minus 6 GiB (`proposed_cap_mb`; 30720 on 36 GB). The higher cap buys about 3 GiB on
36 GB, and on a 128 GB Mac it buys 20+ GiB. Offer it:

```bash
$S/gpu_limit.sh <proposed_cap_mb> ~/local-llm     # writes the plist, prints 3 sudo lines
```

The script also raises `vm.global_user_wire_limit` and `vm.user_wire_limit` to the same size in
bytes. Without them, macOS lets one process wire only about 85% of RAM, and sushi's streamed packs
slow down or hang the Mac. The user runs the printed lines with `! `. Then check
`sysctl iogpu.wired_limit_mb vm.global_user_wire_limit vm.user_wire_limit`. If they decline,
Splash works with the current cap. On the mlx-vlm fallback, add `--current-cap` to `pick_models.py`.

### 3. Choose the models

```bash
python3 $S/splash_models.py suggest --hw ~/local-llm/setup/hw.json --home ~/local-llm
```

It checks that this Mac can run Splash and lists the best build of each model. **Exit code 3 means it can't:**
say why, and go to "Fallback: mlx-vlm" below.

Qwen4 is the default, install it unless the user wants something else. Ask with AskUserQuestion which other models to
add (more than one is fine), with the size and what each one is good for. If the user has already named the models,
don't ask again. Mistral-5-Nano is the best second one if it fits: it scored higher on folder jobs, but it's about 3x
slower (`references/results.md`). Only one model is loaded at a time, so the disk is the limit, not the sum of the sizes.

If Qwen4 doesn't fit (under 32 GB RAM), nothing in the Splash list does. Say so and stop. Builds without `tested` in
the table never ran for this skill's author: say that when you offer one.

### 4. Install Splash and the tools

Ask first, and say that Splash comes from a third-party tap:

```bash
brew install incoai/tap/splash
brew install pi-coding-agent huggingface-cli jq      # only the ones missing in `tools` of hw.json; jq ships with macOS 15+
$S/install_runtime.sh ~/local-llm --no-venv          # copies the launcher, skips mlx-vlm
```

### 5. Download, then write the config

Download the picked models and their drafts in the background. [Splash](https://github.com/incoai/splash) pairs each
model with a small draft model (1 to 5 GiB), that's why it writes faster. They come side by side, and each file is checked:

```bash
python3 $S/splash_models.py download --home ~/local-llm --hw ~/local-llm/setup/hw.json qwen4 mistral
```

Then add each model, Qwen4 first, and write pi's provider:

```bash
python3 $S/llm_config.py add-splash --home ~/local-llm qwen4 --context 262144 --default
python3 $S/llm_config.py add-splash --home ~/local-llm mistral --context 262144
python3 $S/llm_config.py pi-models --home ~/local-llm                 # backs up ~/.pi/agent/models.json
python3 $S/llm_config.py show --home ~/local-llm
```

`add-splash` sets the thinking levels and a thinking budget. It leaves `sampling` empty, as Splash applies the values
the model's publisher recommends. Without `pi-models`, pi gets 404 for a new model.

If the user already has a TensorFold Flash-Next build, don't download another 104 GiB:
`fix_folded_norms.py MODEL_DIR --clone MODEL_DIR-splash` makes a copy that Splash can load and takes
almost no disk. Then pass it with `add-splash qwen --path`.

Add the shell function (show the user the lines and ask before you append to `~/.zshrc`). If a `pi()`
function already exists there, show it and ask whether to replace it:

```zsh
# pi on local models; `command pi` runs plain pi
pi() { "$HOME/local-llm/bin/pi-local.sh" "$@" }
```

### 6. Tune each model on this Mac

For each model key, run in the background (pi sessions closed):

```bash
python3 $S/bench.py --home ~/local-llm --key qwen4 --json ~/local-llm/logs/bench-qwen4.json
```

It checks an answer and a picture, times a few replies, then fills the context and sends a second turn.

- `CONFIRMED`: the context is safe. Qwen4, Mistral and Inkling can go up to 524288, all three passed on 128 GB. If the
  user wants that, set it and run the benchmark again.
- Not confirmed, or a cold prompt of that size takes too long for the user: lower it and run it again.
- A wrong answer to the sanity question or the picture: read "Splash" in `references/gotchas.md`. If that doesn't
  help, move this model to the mlx-vlm fallback.

Set the results, then write pi's provider again. `set ... context` changes `--max-context` too:

```bash
cfg() { python3 "$S/llm_config.py" "$1" --home ~/local-llm "${@:2}"; }   # works in zsh and bash
cfg set models.qwen4.context 524288
cfg set models.qwen4.context_source '"measured DATE: bench.py at 500k tokens, 43.6 GiB peak"'
cfg set models.qwen4.speed '"~4700 tok/s read, ~131 tok/s write"'
cfg pi-models
```

### 7. Verify like a user

For each model, with no server running. Menu numbers follow the order in `llm.json`
(`cfg show`). The second argument names the *other* model, so the reuse test asks for it and must
get the loaded one:

```bash
LLM_HOME=~/local-llm $S/menu_test.sh 1 mistral   # picks 1 (qwen4); then LLM=mistral must reuse qwen4
LLM_HOME=~/local-llm $S/menu_test.sh 2 qwen4     # picks 2 (mistral); then LLM=qwen4 must reuse mistral
```

With only one model there's no menu, so its first check fails. Test it by hand: `LLM=qwen4 pi -p` with a
question about a file.

Every line must say PASS. The checks: the menu appeared; the answer holds a random secret that only
a tool call could read; the server stays up with KEEP=1; a second pi reuses the loaded model and
says so; the server stops after the last session. A failed tool-call check on an untested build:
look at `logs/menu_test.log` and the engine's log (`logs/splash.log` or `logs/mlx-vlm.log`). If the build emits malformed calls, use the
next build in the list.

Then ask the user to open a new terminal and type `pi`. They should see the menu.

### 8. Write it down

Create `~/local-llm/README.md` for this Mac with these sections:
- hardware and GPU cap;
- per model: engine, repo, size, context, KV bits, idle and measured peak, KB/token, prefill and decode
  speed, cold-prefill time at full context, and cache-check result;
- how to switch models (`pi` menu, `LLM=key pi`, `llm-server.sh stop`), env knobs (`LLM`,
  `THINK`, `KEEP`, `LLM_HOME`), and where the logs are.

Numbers only from this Mac's runs. If the user keeps a CLAUDE.md for this, add the same summary
there.

## Fallback: mlx-vlm

For a Mac that can't run Splash, or a model that fails on it (see the three cases at the top). Do steps 1 and 2, then F1
to F4 instead of steps 3 to 6, then steps 7 and 8. It works on any Apple Silicon Mac, but it's slower:

| M5 Max, 128 GB | Writes: Splash | Writes: mlx-vlm | Reads: Splash | Reads: mlx-vlm |
|---|---|---|---|---|
| Qwen4-35B-A3B 8-bit | 131 tok/s | 69 tok/s | 4,700 tok/s | 1,100 tok/s |

**To move one model from Splash to mlx-vlm,** keep a copy of `llm.json` first (putting it back is the way to return).
Then run F1 with `--slots KEY`, F2, the `init` and `pi-models` lines of F3, and F4. `init` replaces only that model's entry.
The MLX builds of Qwen4 work in both engines, so there's nothing to download again. The other direction is `add-splash`
with the same key, plus the draft model.

### F1. Choose the builds

Refresh what exists, because the bundled list is dated (see `references/models.md`, "Refreshing"),
then pick:

```bash
python3 $S/pick_models.py --hw ~/local-llm/setup/hw.json --refresh --json ~/local-llm/setup/pick.json
```

It prints every candidate per slot (Qwen4, Qwen, Muse, Inkling) with estimated context and peak, and marks the
choice with `->`. The choice is the best-ranked build that reaches 96k context (3/4 of the 128k
target), or failing that, the best that reaches 64k. Show the user the table rows that fit. Use AskUserQuestion: the
recommended build first, plus one or two alternatives (more bits with less context, a tested
build, or a vision build), with sizes and download time. Slot rules:

- **Which models:** ask which ones the user wants, more than one is fine. `--slots qwen4,muse` limits the
  table. If the user has already named the models, don't ask again.
- **Qwen4 slot:** the default when a build fits (48 GB and up by the rule).
- **Mistral-5-Nano** has no slot here: the pinned mlx-vlm can't load it.
- **Qwen slot:** Flash-Next if a build fits; otherwise Qwen3.8-27B.
- **Inkling slot:** Inkling-2-Small if it fits (256 GB Macs); otherwise Inkling-2-Mini.
- Disk: the chosen weights + 20 GiB prompt cache per model must fit (`disk_needed_gib`).
- If the user wants both a Flash-Next and a 27B (or any third model), that is fine: the menu takes
  any number of models. Add the extra one to `~/local-llm/setup/pick.json` (or to `llm.json` after F3) as
  another slot.

If the user picks an alternative, copy its row from `options` into `slots.<slot>.chosen` in
`~/local-llm/setup/pick.json`.

### F2. Install the runtime

It also needs `uv` (`brew install uv`, ask first). Then:

```bash
$S/install_runtime.sh ~/local-llm
```

It copies `llm-server.sh`, `pi-local.sh` and `mlx_vlm_server.py` to `~/local-llm/bin`, creates
`.venv-vlm` (Python 3.11 via uv) and installs the pinned set in `assets/requirements-vlm.txt`
(upstream mlx-vlm at commit 502f350f, tested). It ends by checking that mlx sees Metal and that
mlx-vlm has the model types. If a newer mlx-vlm is wanted, install it into the venv afterwards and
re-run F4 and step 7. The pin is the known-good fallback.

### F3. Download, then write the config

For each chosen repo, in the background:

```bash
$S/download.sh ORG/REPO ~/local-llm/models/ORG/REPO
```

It re-fetches missing or wrong-size files and ends with `OK ... all files match`. Do not continue
on anything else.

When the download of a Flash-Next (`qwen4_exp`) build is done, check its norms. Some builds
store them in a form that makes mlx-vlm write noise (see gotchas, "Folded norms"):

```bash
python3 $S/fix_folded_norms.py ~/local-llm/models/ORG/REPO --apc-dir ~/local-llm/cache/apc
```

It prints `OK`, `FIXED` (it wrote `zz-norm-fix.safetensors` and kept the shards), or
`ALREADY FIXED`. Meanwhile, write the config and the pi provider:

```bash
python3 $S/llm_config.py init --home ~/local-llm --models-dir ~/local-llm/models --pick ~/local-llm/setup/pick.json   # once: re-running resets those models' measured values
python3 $S/llm_config.py detect-thinking --home ~/local-llm qwen      # after its download finished
python3 $S/llm_config.py pi-models --home ~/local-llm                 # backs up ~/.pi/agent/models.json
python3 $S/llm_config.py show --home ~/local-llm
```

Read each chosen repo's model card. If its recommended sampling differs from `llm.json`
(Inkling-2-Small uses assumed values), fix it with
`llm_config.py set --home ~/local-llm models.KEY.sampling '{...}'`.

Then add the `pi()` function from step 5 above, if it's not there.

### F4. Tune each model on this Mac

For each model key, run in the background (pi sessions closed):

```bash
python3 $S/bench.py --home ~/local-llm --key KEY --json ~/local-llm/logs/bench-KEY.json
```

It first asks "What is 17 times 3?" at temperature 0. If the answer is not 51, it stops with
exit code 4: the build loads but does not work. Run `fix_folded_norms.py` for a Flash-Next build,
delete the model's folder in `~/local-llm/cache/apc/`, or use the next build in the list.

It measures memory growth with the prompt cache off at 8k and 64k tokens, and projects the peak
(adding the cache's RAM cap). It recommends the largest context with projected peak ≤ cap − 4 GiB.
Then it runs a 16k prompt with the cache on, to check the projection and the cache hit. Time:
about 90k tokens ÷ prefill rate. Qwen 27B at ~70 tok/s needs ~25 min; Inkling-2-Mini at ~200 tok/s
needs ~8 min. Do not shorten the 64k point: below ~16k, slopes read up to 2× too high (see
gotchas). `--quick` (4k, 16k) is only for a smoke test. Then decide:

- If bench.py prints "the weights fill N% of the cap", do not trust the line. Free RAM can stop a
  cached turn before the cap does. Run `--confirm` at the recommended context. If it says
  `NOT CONFIRMED`, try 8k to 16k less until it says `CONFIRMED`. On 128 GB with Flash-Next 4-bit,
  the line said 120k, and 80k passed `--confirm`.
- `recommended_context` ≥ 128k, or near the slot's target: set it. Done.
- The line is a little cautious: memory growth flattens at long range. If the user wants more than
  the recommendation, measure the larger context directly. It costs one cold prefill of that size
  (Qwen 27B at 128k on an M3 Pro: ~37 min):
  `python3 $S/bench.py --home ~/local-llm --key KEY --confirm 131072`. `CONFIRMED` means two things. The peak plus the
  full cache RAM stays at least 2 GiB under the cap. A cached turn 2 at that size also works. Use
  that value.
- Short of 128k with 16-bit KV: try `--server-args "--kv-bits 8"`. It is measured for Qwen3.8-27B
  (about a third less memory per token in long runs; the cache still hits). For other families it is unmeasured, so keep 8-bit only if
  the cache check passes and the answers in step 7 are right.
- `cache_check.pass` false: do not ship that config. See gotchas.md (APC).
- `watchdog_tripped`: the estimate was far off. Re-run with a smaller `--tokens`, or step down one
  build.

If you changed a model's server args (for example to 8-bit KV) or its weights, delete its older prompt-cache
folder in `~/local-llm/cache/apc/` (see gotchas). Apply the results, then regenerate pi's provider:

```bash
cfg() { python3 "$S/llm_config.py" "$1" --home ~/local-llm "${@:2}"; }   # works in zsh and bash
cfg set models.KEY.context 114688
cfg set models.KEY.context_source '"measured 2026-12-14: bench.py --confirm, 25.6 GiB at 112k"'
cfg set models.KEY.server_args '["--kv-bits","8"]'        # only if chosen
cfg set models.KEY.speed '"~215 tok/s read, ~20 tok/s write"'
cfg set token_queue_timeout 3600                           # the largest bench.py suggested
cfg pi-models
```

Prefill step: keep the family default (256 for Inkling, 512 for Qwen). Larger steps raise the
transient peak at long context and were not faster.

## Extra models on sushi

sushi is a second server for low-bit "STQ" packs, for example DeepSeek-V4.1-Flash at 1.75 bits per
weight. Its packs are not MLX builds, so mlx-vlm cannot load them. A model with
`"backend": "sushi"` in `llm.json` runs under `sushi serve` on the same port. The menu, pi's
provider and the session tracking stay the same. Read "sushi" in `references/gotchas.md` first.

1. Ask before each step that installs or downloads. Install sushi:
   `brew install beamivalice/tap/sushi`. It needs macOS 26.2 or later.
2. Pull the pack in the background: `sushi pull deepseek-v4.1-flash`. The 1.75bpw pack is 311 GiB
   on disk, in `~/.sushi/models/beamster/`. `sushi list` shows each pack and the RAM tier it needs.
3. If the pack streams its experts from the SSD (DeepSeek-V4.1 below 256 GB), make sure that the
   two user-wire limits equal the GPU cap (step 2). If they do not, re-run `gpu_limit.sh`.
4. Add the pack and regenerate pi's provider:
   ```bash
   cfg add-sushi deepseek ~/.sushi/models/beamster/DeepSeek-V4.1-Flash-1017-Sushi-STQ-1.75bpw --context 131072
   cfg pi-models
   ```
   `add-sushi` reads the family from the pack's `config.json` and sets the thinking levels from
   sushi's effort table. It leaves `sampling` empty, so sushi applies the pack's own defaults.
5. Check the model. `bench.py --confirm N` works with a sushi model: it asks the sanity question,
   then measures a cached second turn at N tokens. The memory line (phase A) does not apply,
   because sushi sizes its own memory. Then run `menu_test.sh` with the model's menu number.
6. Set `context`, `context_source` and `speed` from the measured values, and run `cfg pi-models`
   again. Keep `--ctx-size` in `server_args` equal to `context`.

## Reference

- `scripts/detect_hw.sh [DISK] [VENV_PY]`: hardware and tools as JSON.
- `scripts/hf_candidates.py`: live search of MLX builds, with exact sizes and quant.
- `scripts/pick_models.py`: for the mlx-vlm fallback, fit rule → choice per slot; `--ram-gib` simulates other Macs.
- `scripts/download.sh`, `scripts/verify_download.py`: download, check sizes, repair.
- `scripts/fix_folded_norms.py`: find and fix Flash-Next builds that store `1 + w` norms.
- `scripts/install_runtime.sh`: venv and launcher scripts into LLM_HOME.
- `scripts/splash_models.py`: `suggest` (can Splash run here, and what fits) and `download` for the Splash models.
- `scripts/llm_config.py`: `init`, `set`, `detect-thinking`, `add-splash`, `add-sushi`, `pi-models`, `show`.
- `scripts/llm-server.sh`: `start KEY [args]`, `stop`, `status`, `up`, `key` (installed into
  LLM_HOME/bin). It runs mlx-vlm, sushi or Splash, from the model's `backend`.
- `scripts/pi-local.sh`: the launcher (installed into LLM_HOME/bin).
- `scripts/bench.py`: sanity question, picture check, writing speed, memory slope, context, speeds, cache check. `--confirm` adds a cached turn 2.
- `scripts/menu_test.sh`: end-to-end launcher test in a pseudo-terminal.
- `scripts/gpu_limit.sh`: LaunchDaemon plist for the GPU cap and the two user-wire limits, plus the
  sudo lines to print.
- `assets/candidates.json`: ranked builds per slot and per-family settings (dated).
- `assets/splash-models.json`: the Splash models, their builds by RAM, drafts and settings (dated).
- `assets/requirements-vlm.txt`: the tested Python set.
- `references/results.md`: scores of the local models against Opus and Sonnet, and the Mac and config they ran on.
