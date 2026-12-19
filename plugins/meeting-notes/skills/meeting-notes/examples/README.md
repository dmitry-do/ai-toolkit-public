# Worked example

One real input → real output, so you can see what the skill makes before you run it. The meeting
is made up (no real people or company), so there's nothing to anonymise.

- **Input:** [`rec/20260605_1400_Transcription_EN.txt`](./rec/20260605_1400_Transcription_EN.txt),
  a raw ~2.5-minute product-sync transcript with the filler of a real recording ("um", "yeah okay",
  false starts). Real recordings use the `YYYYMMDD HHMM Transcription [LANG].txt` name format. This
  copy uses underscores, because claude.ai rejects plugin files with spaces or brackets in their
  names.
- **Output:** [`summaries/2026-06-05_onboarding-redesign-sync.md`](./summaries/2026-06-05_onboarding-redesign-sync.md),
  the summary the skill makes, after the optional `humanizer` pass from step 3 of the workflow (it
  ran here because `humanizer` was installed).

What the example covers:

- **Standard (non-interview) template:** TLDR, discussion points, decisions, action items, next
  steps
- **Action-item format rule:** Each item is a checkbox with a `-- person, timeline` suffix. No
  tables, no `- **Name:** task` lists with bold names (why: see the failure modes in `../SKILL.md`)
- **Heading levels:** Document title is `##`, sections are `###`, never `#`
- **File name:** The `20260605` prefix becomes the `2026-06-05` date, and the topic comes from the
  content, with hyphens

To reproduce, put the transcript in a `rec/` folder at your project root and run `/meeting-notes`
(or say "process the recordings in rec/"). The skill starts one isolated subagent for the file,
writes the summary to `summaries/` and adds it to `RECORDINGS.md`.
