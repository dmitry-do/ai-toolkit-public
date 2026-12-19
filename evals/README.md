# Evals

Two kinds of evals:

- **Accuracy** (most of this README): WER harnesses that measure **speed vs quality** of the
  `audio-transcription` plugin against known ground-truth text, so you can compare transcription
  methods objectively.
- **Behavior**: `behavioral/` is an automated trigger-rate harness for the marketplace skills: Does
  the right phrasing fire the skill, does a near-miss not (see `behavioral/README.md`). Next to it,
  `audio-transcription/`, `meeting-notes/` and `trip-plan/` each have a manual `EVALS.md` with more
  detailed behavior scenarios (backend choice, refusals, isolation, sequencing, privacy gating).

The accuracy harness has two fixture sets:

- The War & Peace audiobook chapter below
- `librispeech/`: chapter-level LibriSpeech test-clean/test-other fixtures and the Hugging Face
  `librispeech_asr_dummy` smoke set (see `librispeech/run_librispeech.py` and
  `librispeech/results.md`)

## Fixture (public domain)

*War and Peace*, Vol 1, Part 1, Chapter 1, **Nathan Haskell Dole** translation
(Tolstoy d. 1910, Dole d. 1935, public domain).

- Audio: LibriVox recording, "War and Peace Vol. 1 (Dole Translation)", section 01
  ("Vol 1 Part 1 Ch 1"), 862s / ~14.4 min.
  <https://librivox.org/war-and-peace-vol-1-1805-1806-by-leo-tolstoy/>
- Reference text: `warandpeace/reference/source_pages_1-11.md`, the proofread canonical text of
  the Dole edition (OCR of the 1889 Crowell scan, corrected by hand against page images).
  OCR origin: <https://archive.org/details/warandpeace01dolegoog>
  ⚠️ Project Gutenberg's *War and Peace* is the **Maude** translation, not Dole. Do NOT use it as
  the reference: Different wording → meaningless WER.

## Layout

```
score.py            self-contained WER/CER + normalization (no deps); also a CLI
test_score.py       unit tests for the scorer
run.py              run a transcribe config -> time it -> score it -> append a results row
results.md          the scoreboard
warandpeace/
  audio/            wap_v1_p1_ch1.mp3 (full), wap_v1_p1_ch1_clip.mp3 (~90s, fast iteration)
  reference/        cleaned Dole text (full + clip) and build_reference.py
  transcripts/      generated outputs (gitignored; regenerate via run.py)
librispeech/        chapter-level LibriSpeech fixtures, runner, and its own results.md
behavioral/         automated trigger-rate harness (scenarios + claude -p responder)
audio-transcription/, meeting-notes/, trip-plan/
                    manual EVALS.md behavior scenarios, one per plugin
```

## How to use

```bash
# 1. (Re)build the Chapter I reference from the proofread canonical text
cd warandpeace/reference
python3 build_reference.py source_pages_1-11.md wap_v1_p1_ch1.txt

# 2. Run the scorer's unit tests
cd ../.. && python3 -m unittest test_score -v

# 3a. (Re)create the framing-free "aligned" audio for apples-to-apples runs (gitignored)
ffmpeg -y -i warandpeace/audio/wap_v1_p1_ch1.mp3 -ss 32.0 -to 855.0 \
    -c:a libmp3lame -q:a 2 warandpeace/audio/wap_v1_p1_ch1_aligned.mp3

# 3b. Run an experiment (everything after `--` is forwarded to transcribe_audio.py)
# (conditioning is off by default now, pass --condition-previous to turn it back on)
python3 run.py --label turbo --audio warandpeace/audio/wap_v1_p1_ch1_aligned.mp3 \
    --ref warandpeace/reference/wap_v1_p1_ch1.txt -- --language en

# 4. Score an existing transcript directly
python3 score.py --ref warandpeace/reference/wap_v1_p1_ch1.txt --hyp warandpeace/transcripts/chunked.md
```

## Caveats when reading WER

Reported WER is a bit higher than the raw ASR error: The narrator reads framing that the book text
doesn't have ("Vol 1 Part 1 1805 Chapter 1", "End of chapter 1"), and French phrases. This affects
all methods the same way, so **relative** comparisons between configs are valid.

## Key findings

The full model × chunk-size sweep is in `results.md`. Main points:

- **Most accurate model: large-v3, the default since 12-Jun 2026.** On LibriSpeech clean/other
  chapters + this fixture (second pass on), large-v3 beats turbo with **3.17% vs 3.33%** weighted
  WER, for ~2.3× wall time (still ~10× realtime). For speed, opt in to turbo with
  `--mlx-model mlx-community/whisper-large-v3-turbo`.
- **Chunk size: flat in the safe zone, a cliff past it.** large-v3 is 3.8-4.3% for n=1-10 (chunks
  ≥ ~82s), but it **jumps to 15% at n=16 (51s chunks)**. That failure is *boundary deletion*
  (~222 words lost), not a loop. Keep chunks well above Whisper's 30s window: The
  `--checkpoint-min-seconds 120` floor makes sure of it. Don't lower it below ~120s.
- **Main cause of loops: `condition_on_previous_text=True`.** It caused repetition-loop
  hallucinations (single-shot large-v3 → 400% WER). With it off (the default now,
  `--condition-previous` turns it back on), they're gone, and even single-shot with no chunking is
  clean (large-v3 4.0%). Chunking is no longer needed to contain loops, only for incremental
  checkpoints.
