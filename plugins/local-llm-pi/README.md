# 🦙 local-llm-pi

local-llm-pi sets up local models on an Apple Silicon Mac and runs them under the [pi](https://pi.dev) coding agent.
Type `pi`, and a menu asks which model to load.

The default is **Qwen4-35B-A3B on [Splash](https://github.com/incoai/splash)**. If your Mac can't run Splash (it needs an
M3 or newer and macOS 26.4), the skill falls back to mlx-vlm. Context size and speed come from measurements on your
Mac, not copied from someone else's.

## 📊 How good are they

19 tasks from my own work, two runs each, 2026-12-29:

| Model | Accuracy | Folder jobs | Direct questions | Typical time per task | Slowest task | Peak memory, full context |
| --- | --- | --- | --- | --- | --- | --- |
| Opus 5.6 (cloud, high) | 91% | 96% | 90% | 57 s | 3.0 min | - |
| Sonnet 5.6 (cloud, high) | 90% | 92% | 90% | 68 s | 2.8 min | - |
| Qwen4 35B | 69% | 77% | 68% | 58 s | 5.5 min | 44 GiB |
| Mistral 5 Nano | 68% | 84% | 65% | 3.1 min | 11.5 min | 58 GiB |
| Qwen3.8 Flash-Next | 58% | 69% | 56% | 84 s | 19.7 min | 81 GiB |
| Inkling 2 Mini | 55% | 75% | 52% | 50 s | 4.6 min | 29 GiB |

Local models ran with low thinking on this Mac:

| | |
| --- | --- |
| Mac | MacBook Pro, Apple M5 Max: 18 CPU cores, 40 GPU cores, 128 GB RAM |
| macOS | 27.3.1 |
| GPU memory cap | 120 GiB (`iogpu.wired_limit_mb=122880`, set by `gpu_limit.sh`) |
| Main engine | Splash 1.9.3, each model with its DFlash2 draft model |
| Fallback engine | mlx-vlm 0.8.4, mlx 0.32.5 |
| Agent | pi, thinking level `low` |

How it was tested, what to be careful with, and the full config: [results.md](./skills/local-llm-pi/references/results.md).

## 🧠 Models

The best build of each model by RAM. Only the 128 GB ones ran on a real Mac, the rest is an estimate from their size, and the
skill measures it on yours:

| Model | 36 GB | 64 GB | 128 GB |
|---|---|---|---|
| **Qwen4-35B-A3B** (default) | 4-bit | 8-bit | 8-bit |
| Mistral-5-Nano | - | - | native MXFP4 |
| Qwen3.8-Flash-Next | - | - | 4-bit |
| Muse-Glimmer-1.5-30B | 4-bit | 8-bit | 8-bit |
| Inkling-2-Mini | original | original | original |

Splash vs the mlx-vlm fallback on the M5 Max:

| Model | Writes: Splash | Writes: mlx-vlm | Reads a long prompt: Splash | Reads: mlx-vlm |
|---|---|---|---|---|
| Qwen4-35B-A3B 8-bit | 131 tok/s | 69 tok/s | 4,700 tok/s | 1,100 tok/s |
| Mistral-5-Nano | 118 tok/s | doesn't load | 3,200 tok/s | - |
| Qwen3.8-Flash-Next 4-bit | 118 tok/s | 31-45 tok/s | 2,300 tok/s | 770 tok/s |
| Muse-Glimmer-1.5 8-bit | 46 tok/s | 14 tok/s | 560 tok/s | 435 tok/s |
| Inkling-2-Mini | 81 tok/s | 43 tok/s | 1,300 tok/s | 900 tok/s |

The long prompts were about 250k tokens on Splash and 64k to 125k on mlx-vlm, so the reading speeds are not like for like.
Inkling ran a different build on each engine.

The skill can also add a [sushi](https://github.com/beamivalice/sushi) pack, e.g. **DeepSeek-V4.1-Flash** at 1.75 bits per
weight.

## ⚙️ How it works

```
pi -> pi-local.sh (menu, session tracking) -> llm-server.sh -> Splash :8092 (or mlx-vlm, or sushi)
```

- **Engine check first.** The skill reads your chip and macOS version, then takes Splash or the mlx-vlm fallback and
  tells you why
- **Measure, then set.** `bench.py` fills the context, checks the peak memory and a cached second turn, and sets the
  context from that
- **One registry.** `llm.json` lists the models. The launcher's menu, the server arguments and pi's `models.json` all
  come from it
- **End-to-end test.** It answers the menu in a pseudo-terminal and asks pi for a sentence that only a real tool call can
  read. It also checks that a second pi session reuses the loaded model and that the server stops after the last one
- **A sanity question first.** Before the benchmarks, `bench.py` asks "What is 17 times 3?". A build that loads but
  doesn't answer stops the run in a minute
- **Known issues fixed.** Broken downloads, builds that load but write noise, prompt caches that are off by default.
  Details in [gotchas.md](./skills/local-llm-pi/references/gotchas.md)
- **No sudo by Claude.** Raising the GPU memory cap needs root. The skill writes the LaunchDaemon plist and prints the
  commands for you to run

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install local-llm-pi@ai-toolkit-public
```

## 🚀 How to use

1. On the Mac you want to set up, open Claude Code and say: "which local models fit this Mac? Set them up for pi".
2. Tell it the chip and RAM when it asks. It checks your answer against the hardware.
3. If it offers to raise the GPU memory cap, run the `sudo` lines it prints (type `! ` before each).
4. Take Qwen4, and pick more models from the table if you want them. It shows the size of each.
5. Let it download, install and benchmark. Qwen4 8-bit is 56 GB.
6. Open a new terminal and type `pi`. With more than one model, a menu asks which one to load. `LLM=qwen4 pi` skips the
   menu, and `command pi` runs plain pi.

The skill writes `~/local-llm/README.md` with the numbers it measured on your Mac.

## 🌐 Claude Web

Claude Code only, not claude.ai. It installs software, downloads models and runs benchmarks on your Mac. On claude.ai it
can only explain which builds would fit.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
