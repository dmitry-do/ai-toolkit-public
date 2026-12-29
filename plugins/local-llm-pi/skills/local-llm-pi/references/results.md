# Results: local models against Opus and Sonnet

Finished on 2026-12-29. All local models ran on one Mac, on Splash, with low thinking.

| Model | Accuracy | Folder jobs | Direct questions | Typical time per task | Slowest task | Peak memory, full context |
| --- | --- | --- | --- | --- | --- | --- |
| Opus 5.6 (cloud, high) | 91% | 96% | 90% | 57 s | 3.0 min | - |
| Sonnet 5.6 (cloud, high) | 90% | 92% | 90% | 68 s | 2.8 min | - |
| Qwen4 35B | 69% | 77% | 68% | 58 s | 5.5 min | 44 GiB |
| Mistral 5 Nano | 68% | 84% | 65% | 3.1 min | 11.5 min | 58 GiB |
| Qwen3.8 Flash-Next | 58% | 69% | 56% | 84 s | 19.7 min | 81 GiB |
| Inkling 2 Mini | 55% | 75% | 52% | 50 s | 4.6 min | 29 GiB |

**In short:** Qwen4 and Mistral-5-Nano are a tie on accuracy, and Qwen4 is about 3x faster. That's why Qwen4 is the default.
Opus and Sonnet are about 20 points better.

## What was tested

- 19 tasks from my own work: meeting notes, issue triage, analytics, writing, code review and three folder jobs. Each one
  ran twice. The tasks are private, so they are not in this repo
- Accuracy is the weighted share of the rubric points that an answer got. Two judges (Fable 5.2 and Qwen3.8-Flash-Next)
  graded shuffled answers with no names on them, and every disagreement got a blind recheck
- Folder jobs: the model works on files, in pi (local) or Claude Code (cloud). Direct questions: one prompt, one answer

## Read it with care

- **Qwen4 vs Qwen3.8:** 11 points more, 95% range 6 to 16. That's a real gap
- **Qwen4 vs Mistral:** 1.6 points, 95% range -1.7 to 5.0. That's a tie. Mistral is ahead on folder jobs, but there are only three
- The main judge is a Claude model, so it may favour Opus and Sonnet
- The cloud models ran on high effort, 3 tasks at a time, so compare their times only roughly

## The Mac

| | |
| --- | --- |
| Mac | MacBook Pro, Apple M5 Max: 18 CPU cores, 40 GPU cores, 128 GB RAM |
| macOS | 27.3.1 |
| GPU memory cap | 120 GiB (`iogpu.wired_limit_mb=122880`, set by `gpu_limit.sh`) |
| Main engine | Splash 1.9.3, each model with its DFlash2 draft model |
| Fallback engine | mlx-vlm 0.8.4, mlx 0.32.5 |
| Agent | pi, thinking level `low` |

Speed and memory on it, one model loaded at a time:

| Model | Writes | Context | First read of the full context | Peak memory |
| --- | --- | --- | --- | --- |
| Qwen4-35B-A3B 8-bit | 131 tok/s | 512k | 100 s | 44 GiB |
| Mistral-5-Nano | 118 tok/s | 512k | 3 min | 58 GiB |
| Qwen3.8-Flash-Next 4-bit | 118 tok/s | 256k (its limit) | 110 s | 81 GiB |
| Inkling-2-Mini | 81 tok/s | 512k | 8.5 min | 29 GiB |

The three 512k models found 10 of 10 facts hidden in about 500k tokens. It's plain lookup, it doesn't show how well they
reason over a long text.

## The config

The main part of `llm.json` on that Mac, with short paths. `add-splash` writes these entries for you, so don't copy it: set the context from
your own `bench.py` run.

```json
{
  "thinking": "low",
  "default": "qwen4",
  "models": {
    "qwen4": {
      "backend": "splash",
      "repo": "mlx-community/Qwen4-35B-A3B-8bit",
      "draft_path": "~/local-llm/models/incoai/Qwen4-35B-A3B-DFlash2",
      "server_args": ["--max-context", "524288", "--strict-thinking", "auto", "--thinking-token-budget", "24576"],
      "context": 524288,
      "max_tokens": 32768,
      "thinking_levels": ["low", "high", "xhigh"],
      "sampling_off": {
        "temperature": 0.7,
        "top_p": 0.8,
        "presence_penalty": 1.5
      }
    },
    "mistral": {
      "backend": "splash",
      "repo": "mlx-community/NemoChonk-Nano-95B-A7B-Preview-oQ4e-mtp",
      "draft_path": "~/local-llm/models/tlwu/NemoChonk-Nano-95B-A7B-DFlash2",
      "server_args": ["--max-context", "524288", "--thinking-token-budget", "24576"],
      "context": 524288,
      "max_tokens": 32768,
      "thinking_levels": ["low", "high", "max"]
    }
  }
}
```

Qwen4 has a 20 GB lookup table that stays on the SSD. Keeping it in RAM (`--ple-memory off`) took 20 GiB more and read a
250k prompt no faster: 50 s against 46-50 s.
