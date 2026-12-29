# 🧩 Plugins

All plugins of the [ai-toolkit-public](../README.md) marketplace, one directory per plugin. Each
directory has `.claude-plugin/plugin.json` and usually `skills/<name>/SKILL.md` (hook-only plugins
have none). Click a plugin for its own README.

| Plugin | What it does | Source |
| --- | --- | --- |
| 🗺️ [`trip-plan`](./trip-plan) | Itineraries ordered around opening hours, travel time and anchors → an editable Markdown plan, then a self-contained HTML file and an installable PWA. Blocks the build on booking codes or personal data. | Mine |
| 🎙️ [`audio-transcription`](./audio-transcription) | `wav`/`mp3`/`m4a` → timestamped Markdown with Whisper (`mlx-whisper` on Apple Silicon, `openai-whisper` elsewhere). | Mine |
| 📝 [`meeting-notes`](./meeting-notes) | Raw transcripts in `rec/` → readable meeting summaries, one isolated subagent per transcript. | Mine |
| 🧾 [`session-cost-stamp`](./session-cost-stamp) | At session end, writes worked time, context % and cost into the transcript as the session title (shows on `--resume`, stays in the file). Needs a statusLine that writes the stash. | Mine |
| 🦙 [`local-llm-pi`](./local-llm-pi) | Runs Qwen4 on Splash under the pi coding agent, with mlx-vlm as the fallback engine. Also suggests Mistral-5-Nano, Qwen3.8, Muse-Glimmer and Inkling 2 where they fit, and tunes them from measurements on your Mac. Has scores against Opus and Sonnet. Claude Code on Apple Silicon only. | Mine |
| 🧹 [`deslop`](./deslop) | Reworks a document in two passes on `claude-opus-4-8`: Checks every claim against its source, then makes the prose direct. Bundled agent pins the model, one isolated subagent per document. | Mine |

## 📦 Install

In Claude Code:

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install <plugin-name>@ai-toolkit-public
```

## 🗂️ Layout

```
plugins/<name>/
  .claude-plugin/plugin.json   # manifest (name, version, description, author)
  skills/<name>/SKILL.md        # the skill itself (absent in hook-only plugins)
  skills/<name>/scripts/        # bundled scripts (audio-transcription, trip-plan)
  skills/<name>/reference/       # reference docs (trip-plan)
  agents/<name>.md               # bundled subagent, pins its model (deslop)
  hooks/hooks.json               # lifecycle hooks (session-cost-stamp)
  scripts/                       # hook + statusline scripts (session-cost-stamp)
```

Each plugin README has a **Demo** of it running, then **How it works** (a diagram of the moving
parts), then install steps for Claude Code and Claude Web. local-llm-pi has no Demo and adds
**How to use** (step by step).

All images are generated: the diagram and the GIF by
[`scripts/docs-assets/build.py`](../scripts/docs-assets/README.md), the screenshots by `shots.py`
next to it. They all live in `docs/assets/`, not in a plugin, so a plugin you install carries no
pictures.

See the root [LICENSE](../LICENSE).
