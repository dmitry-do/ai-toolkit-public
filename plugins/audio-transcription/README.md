# 🎙️ audio-transcription

audio-transcription runs Whisper over your local audio and video files and gives back timestamped
Markdown you can read and grep. To find the two minutes you need in an hour of recording, you search
instead of listening again. It picks the fastest Whisper build for your hardware (`mlx-whisper` on
Apple Silicon, `openai-whisper` elsewhere), and ffmpeg takes the audio track out of video. Works on
one file or a whole folder. For noisy, accented or far-mic audio, `faster-whisper` is opt-in.

## 🎬 Demo

The dependency check, a plain-language request, 87 seconds of audio transcribed in about 8, and the
Markdown it wrote.

![audio-transcription demo](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/audio-transcription-demo.png)

## ⚙️ How it works

![How audio-transcription works](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/audio-transcription-how-it-works.png)

Whisper fails in a few known ways. Each stage is there to stop one of them:

- **Preflight** picks the backend from your platform, not from the flag you passed, and refuses the
  slower, less accurate build on Apple Silicon.
- **Segmenter** keeps chunks long enough for context, skips long silences (Whisper hallucinates
  there) and moves every cut onto a real pause, so no word gets split.
- **Decode loop** runs one chunk at a time with the repetition trap off, and rewrites the Markdown
  after each chunk. To resume an interrupted job, run the same command again, no flag needed.
- **Second pass** checks the finished transcript against the audio: It re-transcribes voiced gaps,
  drops hallucinated overlays and re-runs the segments that Whisper's own confidence flags.

All numbers behind these defaults are measured with the harnesses in [`evals/`](../../evals).

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install audio-transcription@ai-toolkit-public
```

## 🌐 Claude Web

Build the zip with `scripts/package-plugin.sh audio-transcription` and upload it in
**Customize → Plugins**. Upload the recording there too. The claude.ai sandbox is a Linux CPU
machine with no MLX, so the skill installs the portable `openai-whisper` backend (it asks first) and
uses a smaller model. That's slower and less accurate than the local default. If the sandbox can't
install packages, the skill says so, and the recording needs Claude Code.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
