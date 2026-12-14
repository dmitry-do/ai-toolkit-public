# 🦙 local-llm-pi

local-llm-pi sets up local coding models on an Apple Silicon Mac and runs them under the
[pi](https://pi.dev) coding agent. Type `pi` and a menu asks which model to load. It picks the best
build of **Qwen3.8-Flash-Next** your Mac can hold, falling back to **Qwen3.8-27B** when Flash-Next
does not fit, plus the best **Inkling 2** (Small on 256 GB Macs, Mini elsewhere). The models are
served with mlx-vlm. Context size, KV-cache bits and timeouts are set from measurements on your
Mac, not copied from someone else's.

## ⚙️ How it works

```
pi -> pi-local.sh (menu, session tracking) -> llm-server.sh -> mlx_vlm.server :8092
                                                               prompt cache on, MLX pool capped
```

- **Fit first, then measure.** A fit rule (weights + KV per token + transient ≤ GPU cap − 4 GiB)
  picks the builds and a starting context. Then `bench.py` measures how fast memory really grows
  on your Mac and sets the context from that.
- **One registry.** `llm.json` lists the models. The launcher's menu, the server arguments and
  pi's `models.json` all come from it.
- **Proof, not hope.** The end-to-end test answers the menu in a pseudo-terminal and asks pi for a
  secret that only a real tool call can read. It also checks that a second pi session reuses the
  loaded model and that the server stops after the last one.
- **Lessons built in.** It works around 0-byte shards from `hf download`, mlx-vlm's prompt cache
  being off by default, its 600 s token timeout during long prefills, its missing top-k default,
  and buffer-pool growth. Some Flash-Next builds store their norms as `1 + w`. They load, but
  they write noise, and the skill fixes them. It also sets a prompt-cache reserve that suits large
  Macs. See `skills/local-llm-pi/references/gotchas.md`.
- **A sanity question first.** Before the benchmarks, `bench.py` asks "What is 17 times 3?". A
  build that loads but does not answer stops the run in a minute.
- **No sudo by Claude.** Raising the GPU memory cap needs root. The skill writes the LaunchDaemon
  plist and prints the commands for you to run.

| Mac | Qwen slot | Inkling slot |
|---|---|---|
| 36 GB | Qwen3.8-27B lean 4-bit, 96–128k (8-bit KV) | Inkling-2-Mini 4-bit, 112k |
| 64 GB | Flash-Next 141B pruned (Niwaki) | Inkling-2-Mini mixed 4/8-bit |
| 128 GB | Flash-Next 4-bit, 80k (norms fixed) | Inkling-2-Mini mixed 4/8-bit, 128k |
| 256 GB | Flash-Next 8-bit | Inkling-2-Small |

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install local-llm-pi@ai-toolkit-public
```

## 🚀 How to use

1. On the Mac you want to set up, open Claude Code and say: "set up local Qwen and Inkling for pi
   on this Mac".
2. Tell it the chip and RAM when it asks. It checks your answer against the hardware.
3. If it offers to raise the GPU memory cap, run the `sudo` lines it prints (type `! ` before each).
4. Pick the builds from the table it shows. The recommended one comes first, with size and
   download time.
5. Let it download, install and benchmark. Expect 15 GB to 400 GB of downloads, depending on the
   Mac, and about 10–40 minutes of benchmarks per model.
6. Open a new terminal and type `pi`. A menu asks which model to load. `LLM=qwen pi` skips the
   menu, and `command pi` runs plain pi.

The skill writes `~/local-llm/README.md` with the numbers it measured on your Mac.

## 🌐 Claude Web

Claude Code only, not claude.ai. It installs software, downloads models and runs benchmarks on
your Mac. On claude.ai it can only explain which builds would fit.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
