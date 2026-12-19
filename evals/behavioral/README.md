# Behavioral evals: trigger rate

The WER harness one level up checks that a *script* is accurate. This harness checks that a *skill
triggers*: High recall on phrasings that should fire it, no false fires on near-misses that should
not. Skills measurably under-trigger, and the fix goes in the SKILL.md `description`. This harness
shows which side fails.

One script and one JSON per skill in `scenarios/` (10 should-fire / 10 should-not each, balanced so
the two rates compare). The manual, more detailed behavior scenarios are in the per-plugin
`evals/<plugin>/EVALS.md` files. This harness automates only the trigger part.

## Commands

```sh
# deterministic, no model: checks that every scenario file is well-formed and balanced
python3 run_behavioral.py --validate

# prove the scoring math end-to-end with a built-in oracle responder (no model)
python3 run_behavioral.py --self-test

# live: ask a responder "would this skill fire?" for each phrasing and score it
python3 run_behavioral.py --run --responder './responders/claude_trigger.sh {skill}'

# one skill only
python3 run_behavioral.py --run --skill meeting-notes --responder './responders/claude_trigger.sh {skill}'
```

`--run` writes a dated JSON (confusion matrix, metrics, the exact misses and false fires) to
`results/`. Raw output is gitignored and can be regenerated. The numbers worth keeping go in the
Results section below.

## The responder

A responder is any command that reads one user phrasing on stdin and prints
`{"fired": true|false}` as its last stdout line. `{skill}` / `{desc}` in the `--responder` string
get replaced per scenario file. With another responder, the same scenarios run on another runtime
(Codex, OpenCode), a start for a portability study.

`responders/claude_trigger.sh` is the one for Claude: It gives `claude -p` the skill name and
description, asks if Claude Code would invoke the skill, and normalizes the reply to strict JSON.
It reads the description from `scenarios/<skill>.json` itself (so no free text goes through the
shell command line). The model comes from `CLAUDE_TRIGGER_MODEL`: Default is `haiku` for cheap
smoke runs. For numbers you want to keep, run again with your daily-driver model:

```sh
CLAUDE_TRIGGER_MODEL=sonnet python3 run_behavioral.py --run \
  --responder './responders/claude_trigger.sh {skill}'
```

⚠️ Each scenario file has a snapshot of the skill description. If the SKILL.md frontmatter changes,
update the snapshot, or the results no longer match what ships.

## Results

| Date | Model | Skill | Trigger rate | False-fire rate | F1 |
| --- | --- | --- | --- | --- | --- |
| 2026-07-06 | haiku | audio-transcription | 100% (10/10) | 0% (0/10) | 1.00 |
| 2026-07-06 | haiku | meeting-notes | 100% (10/10) | 0% (0/10) | 1.00 |
| 2026-08-21 | haiku | trip-plan | 100% (10/10) | 0% (0/10) | 1.00 |

All pass on the current descriptions. The should-not sets test the judge too (mp3→wav conversion,
diarization, voiceover generation are all correctly refused). Yet a perfect score also means these
phrasings no longer separate the cases. When a description changes, add new borderline phrasings
before you trust the next run.
