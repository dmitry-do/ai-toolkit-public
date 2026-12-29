# 🧰 ai-toolkit-public

A public subset of my Claude Code plugins: trip planning, audio transcription, meeting notes, a
session-cost stamp, doc cleanup and local LLMs for the pi agent. The eval harness behind the
transcription work is here too.

## 📦 Install

In Claude Code:

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install <plugin-name>@ai-toolkit-public
```

On claude.ai, all plugins work except `session-cost-stamp` and `local-llm-pi`. Build a zip and
upload it in **Customize → Plugins → Upload a plugin**:

```
scripts/package-plugin.sh <plugin-name>    # or --all; writes dist/<plugin-name>-<version>.zip
```

## 🧩 What's inside

| Plugin | What it does | Source |
| --- | --- | --- |
| 🗺️ [`trip-plan`](./plugins/trip-plan) | Plans a trip or reviews the one you have, then ships it as an editable Markdown plan, an offline HTML file and an installable home-screen app. Stops the build if the file still has booking codes or personal details. | Mine |
| 🎙️ [`audio-transcription`](./plugins/audio-transcription) | Turns `wav`/`mp3`/`m4a` recordings into timestamped Markdown with Whisper: `mlx-whisper` on Apple Silicon, `openai-whisper` elsewhere. | Mine |
| 📝 [`meeting-notes`](./plugins/meeting-notes) | Turns raw transcripts in `rec/` into meeting summaries that are easy to read. | Mine |
| 🧾 [`session-cost-stamp`](./plugins/session-cost-stamp) | At session end, writes worked time, context % and cost into the transcript as the session title, so you see them on `--resume`. Needs a statusLine that writes the stash. | Mine |
| 🦙 [`local-llm-pi`](./plugins/local-llm-pi) | Runs Qwen4 on Splash under the pi coding agent, with mlx-vlm as the fallback engine. Also suggests Mistral-5-Nano, Qwen3.8, Muse-Glimmer and Inkling 2 where they fit, and tunes them from measurements on your Mac. Has scores against Opus and Sonnet. Claude Code on Apple Silicon only. | Mine |
| 🧹 [`deslop`](./plugins/deslop) | Reworks a document in two passes: Checks every claim against its source, then makes the prose direct. In Claude Code it runs on a bundled `claude-opus-4-8` subagent. | Mine |

Each plugin README has a **Demo** of it running, then **How it works** (a diagram of the moving
parts), then install steps for Claude Code and Claude Web. local-llm-pi has no Demo and adds
**How to use** (step by step). The index is in [`plugins/`](./plugins).

## 🧪 Evals

[`evals/`](./evals) has two harnesses:

- Speed vs quality for `audio-transcription`: reproducible WER numbers on a public-domain LibriVox
  *War & Peace* fixture
- Behavioral trigger rate for the skills: the right phrasing should fire a skill, a near-miss
  should not

Details in [`evals/README.md`](./evals/README.md).

## 📜 License

[MIT](./LICENSE) covers the marketplace wrapper and the plugins.
