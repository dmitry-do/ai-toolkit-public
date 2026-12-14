# 🧰 ai-toolkit-public

A curated public subset of my Claude Code plugins: trip planning, audio transcription, meeting notes, a session-cost stamp, and local LLMs for the pi agent — plus the eval harness behind the transcription work.

## 📦 Install

Inside Claude Code:

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install <plugin-name>@ai-toolkit-public
```

On claude.ai, the same plugins upload as zips in **Customize → Plugins → Upload a plugin**. Every
plugin except `session-cost-stamp` and `local-llm-pi` works there:

```
scripts/package-plugin.sh <plugin-name>    # or --all; writes dist/<plugin-name>-<version>.zip
```

## 🧩 What's inside

| Plugin | What it does | Source |
| --- | --- | --- |
| 🗺️ [`trip-plan`](./plugins/trip-plan) | Plans a trip, reviews one you already have, then ships it as an editable Markdown plan, an offline HTML file, and an installable home-screen app. Refuses to build if booking codes or personal details are still in the file. | Mine |
| 🎙️ [`audio-transcription`](./plugins/audio-transcription) | Turns `wav`/`mp3`/`m4a` recordings into timestamped Markdown with Whisper. Uses `mlx-whisper` on Apple Silicon, `openai-whisper` everywhere else. | Mine |
| 📝 [`meeting-notes`](./plugins/meeting-notes) | Cleans raw transcripts in `rec/` into meeting summaries you can actually read. | Mine |
| 🧾 [`session-cost-stamp`](./plugins/session-cost-stamp) | At session end, stamps the session's worked-time, context %, and cost into the transcript as its title, so it shows on `--resume`. Needs a statusLine that writes the stash. | Mine |
| 🦙 [`local-llm-pi`](./plugins/local-llm-pi) | Runs the best Qwen3.8 (Flash-Next or 27B) and Inkling 2 builds your Mac can hold under the pi coding agent, served by mlx-vlm and tuned from measurements on that Mac. Claude Code on Apple Silicon only. | Mine |

Every plugin README opens the same way: **How it works** (a diagram of the moving parts), then a **Demo** of it running, then **How to use** (step by step, with the real input and the real output). [`plugins/`](./plugins) has the index.

## 🧪 Evals

[`evals/`](./evals) holds the speed-vs-quality harness for `audio-transcription`, with reproducible WER numbers and a public-domain LibriVox *War & Peace* fixture, plus a behavioral trigger-rate harness for the skills (does the right phrasing fire them, do near-misses hold). See [`evals/README.md`](./evals/README.md).

## 📜 License

[MIT](./LICENSE) covers the marketplace wrapper and the plugins.
