---
name: local-llm-pi
description: Set up local coding LLMs on an Apple Silicon Mac. Picks the best build of Qwen3.8-Flash-Next (or Qwen3.8-27B when Flash-Next does not fit) and of Inkling 2 (Small or Mini) for the Mac's RAM, downloads and checks it, and serves it with mlx-vlm (prompt cache, memory caps). It wires the `pi` coding agent to it through a launcher that asks which model to load, tunes context, KV-cache bits and timeouts from measurements on that Mac, and proves tool calls and cache hits work. Use it when the user wants to run Qwen, Flash-Next, Inkling or another local model with pi, set up or re-tune local LLMs on a new Mac, "make pi work offline", or asks which local model fits their Mac, even if they do not name mlx-vlm or this skill.
---

# Local LLMs for pi on a Mac (mlx-vlm)

This skill rebuilds, on any Apple Silicon Mac, a setup proven on an M3 Pro with 36 GB:

```
pi (zsh function) -> LLM_HOME/bin/pi-local.sh  --menu-->  llm-server.sh start KEY
                                                           -> mlx_vlm_server.py (MLX buffer-pool cap)
                                                           -> mlx_vlm.server on 127.0.0.1:8092
                                                              (prompt cache on, tool-call parsers)
pi --provider mlx-local --model <pi_name>   <-- ~/.pi/agent/models.json (generated from llm.json)
```

One file, `LLM_HOME/llm.json`, describes the models: path, pi name, prefill step, server args,
context, sampling and effort levels. Every script reads it. Only one model is loaded at a time.
The launcher reuses whatever is loaded, and the last pi session to exit stops the server.

Numbers from the 36 GB Mac guide the defaults, but this Mac's numbers come from measuring this
Mac. That is the point of step 6: the fit rule is an estimate, and the measured peak decides.

Scripts are in `scripts/` next to this file, referred to below as `$S` (set it:
`S=<this skill's folder>/scripts`). They need zsh, curl, jq and a Python 3.9+ (macOS's
`/usr/bin/python3` works; on a fresh Mac it needs the Xcode Command Line Tools, which Homebrew
installs anyway). Read `references/gotchas.md` before you debug
anything. Read `references/models.md` when you choose builds. Read `references/tuning.md` for
the worked example with all the numbers.

This skill needs a terminal on the Mac (Claude Code). Without a shell (claude.ai), explain the
plan from `references/models.md` and stop. Downloads, sudo and benchmarks cannot be done from
there.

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

Ask the user which Mac this is (chip, RAM) and how much disk they will give to models. A 4-bit
Flash-Next alone is 104 GiB. Also ask where to install. Defaults: `LLM_HOME=~/local-llm`, models
in `~/local-llm/models/<org>/<repo>`. Then check their answer against the machine:

```bash
mkdir -p ~/local-llm/setup
$S/detect_hw.sh ~/local-llm > ~/local-llm/setup/hw.json && cat ~/local-llm/setup/hw.json
```

If the answer and the detection differ, trust the detection and say so. If the skill runs on a
different Mac than the one being planned for (the user only wants a plan), use
`pick_models.py --ram-gib N` and stop after step 3.

Not Apple Silicon (`arch` is not arm64): stop. MLX needs Apple Silicon.

### 2. GPU memory cap

`wired_limit_mb` 0 means the macOS default, about 2/3–3/4 of RAM. The setup was tuned with the cap
raised to RAM minus 6 GiB (`proposed_cap_mb`; 30720 on 36 GB). The higher cap buys about 3 GiB on
36 GB, and on a 128 GB Mac it buys 20+ GiB. Offer it:

```bash
$S/gpu_limit.sh <proposed_cap_mb> ~/local-llm     # writes the plist, prints 3 sudo lines
```

The user runs the printed lines with `! `. Then check `sysctl iogpu.wired_limit_mb`. If they decline,
use `--current-cap` in step 3 and the current cap everywhere.

### 3. Choose the models

Refresh what exists, because the bundled list is dated (see `references/models.md`, "Refreshing"),
then pick:

```bash
python3 $S/pick_models.py --hw ~/local-llm/setup/hw.json --refresh --json ~/local-llm/setup/pick.json
```

It prints every candidate per slot (Qwen, Inkling) with estimated context and peak, and marks the
choice with `->`. The choice is the best-ranked build that reaches 96k context (3/4 of the 128k
target), or failing that, the best that reaches 64k. Show the user the table rows that fit. Use AskUserQuestion: the
recommended build first, plus one or two alternatives (more bits with less context, a tested
build, or a vision build), with sizes and download time. Slot rules:

- **Qwen slot:** Flash-Next if a build fits; otherwise Qwen3.8-27B.
- **Inkling slot:** Inkling-2-Small if it fits (256 GB Macs); otherwise Inkling-2-Mini.
- Disk: the chosen weights + 20 GiB prompt cache per model must fit (`disk_needed_gib`).
- If the user wants both a Flash-Next and a 27B (or any third model), that is fine: the menu takes
  any number of models. Add the extra one to `~/local-llm/setup/pick.json` (or to `llm.json` after step 5) as
  another slot.

If the user picks an alternative, copy its row from `options` into `slots.<slot>.chosen` in
`~/local-llm/setup/pick.json`.

### 4. Install tools and the runtime

Check `tools` in `~/local-llm/setup/hw.json`. Missing ones (ask first):
`brew install pi-coding-agent huggingface-cli uv jq` (jq ships with macOS 15+). Then:

```bash
$S/install_runtime.sh ~/local-llm
```

It copies `llm-server.sh`, `pi-local.sh` and `mlx_vlm_server.py` to `~/local-llm/bin`, creates
`.venv-vlm` (Python 3.11 via uv) and installs the pinned set in `assets/requirements-vlm.txt`
(upstream mlx-vlm at commit 502f350f, tested). It ends by checking that mlx sees Metal and that
mlx-vlm has the model types. If a newer mlx-vlm is wanted, install it into the venv afterwards and
re-run the tests in steps 6–7. The pin is the known-good fallback.

### 5. Download, then write the config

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

Add the shell function (show the user the lines and ask before you append to `~/.zshrc`). If a `pi()`
function already exists there, show it and ask whether to replace it:

```zsh
# pi on local models (mlx-vlm); `command pi` runs plain pi
pi() { "$HOME/local-llm/bin/pi-local.sh" "$@" }
```

### 6. Tune each model on this Mac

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

### 7. Verify like a user

For each model, with no server running. Menu numbers follow the order in `llm.json`
(`cfg show`). The second argument names the *other* model, so the reuse test asks for it and must
get the loaded one:

```bash
LLM_HOME=~/local-llm $S/menu_test.sh 1 inkling   # picks 1 (qwen); then LLM=inkling must reuse qwen
LLM_HOME=~/local-llm $S/menu_test.sh 2 qwen      # picks 2 (inkling); then LLM=qwen must reuse inkling
```

Every line must say PASS. The checks: the menu appeared; the answer holds a random secret that only
a tool call could read; the server stays up with KEEP=1; a second pi reuses the loaded model and
says so; the server stops after the last session. A failed tool-call check on an untested build:
look at `logs/menu_test.log` and `logs/mlx-vlm.log`. If the build emits malformed calls, use the
next build in the list.

Then ask the user to open a new terminal and type `pi`. They should see the menu.

### 8. Write it down

Create `~/local-llm/README.md` for this Mac with these sections:
- hardware and GPU cap;
- per model: repo, size, context, KV bits, idle and measured peak, KB/token, prefill and decode
  speed, cold-prefill time at full context, and cache-check result;
- how to switch models (`pi` menu, `LLM=key pi`, `llm-server.sh stop`), env knobs (`LLM`,
  `THINK`, `KEEP`, `LLM_HOME`), and where the logs are.

Numbers only from this Mac's runs. If the user keeps a CLAUDE.md for this, add the same summary
there.

## Reference

- `scripts/detect_hw.sh [DISK] [VENV_PY]`: hardware and tools as JSON.
- `scripts/hf_candidates.py`: live search of MLX builds, with exact sizes and quant.
- `scripts/pick_models.py`: fit rule → choice per slot; `--ram-gib` simulates other Macs.
- `scripts/download.sh`, `scripts/verify_download.py`: download, check sizes, repair.
- `scripts/fix_folded_norms.py`: find and fix Flash-Next builds that store `1 + w` norms.
- `scripts/install_runtime.sh`: venv and launcher scripts into LLM_HOME.
- `scripts/llm_config.py`: `init`, `set`, `detect-thinking`, `pi-models`, `show`.
- `scripts/llm-server.sh`: `start KEY [args]`, `stop`, `status` (installed into LLM_HOME/bin).
- `scripts/pi-local.sh`: the launcher (installed into LLM_HOME/bin).
- `scripts/bench.py`: sanity question, memory slope, context, speeds, cache check. `--confirm` adds a cached turn 2.
- `scripts/menu_test.sh`: end-to-end launcher test in a pseudo-terminal.
- `scripts/gpu_limit.sh`: LaunchDaemon plist plus the sudo lines to print.
- `assets/candidates.json`: ranked builds per slot and per-family settings (dated).
- `assets/requirements-vlm.txt`: the tested Python set.
