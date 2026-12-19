# 📝 meeting-notes

meeting-notes turns a folder of meeting transcripts into one readable summary per meeting: TLDR,
decisions, and action items with a name and a date on each. It finds the new transcripts, gives
each one its own isolated subagent and runs them in parallel.

## 🎬 Demo

Finding the new transcripts mechanically, the parallel subagents, a clean tell check, stowing what's
done, and the summary that came out.

![meeting-notes demo](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/meeting-notes-demo.png)

## ⚙️ How it works

![How meeting-notes works](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/meeting-notes-how-it-works.png)

Most of the design protects against two failures that you won't see unless you look for them:

- **Cross-contamination.** One context that summarises six meetings mixes them up: A decision from
  Tuesday turns up in Monday's notes. So each transcript gets its own isolated subagent. They're
  independent, so they run in parallel. No need to `/clear` between files.
- **Silent subagent.** A subagent can end its turn with no error after it reads the transcript but
  before it writes anything, and nothing about it looks like a failure. A reconcile step checks
  that every launched transcript has a summary on disk and resumes the ones that don't. Without
  this step, a meeting is lost for good.

Two more rules:

- Only the orchestrator writes the tracker, so parallel rows can't race and get lost
- A row is written before its transcript is stowed, so each transcript is always in at least one
  ledger

A mechanical tell check greps each new summary and sends only the files with hits to
[`humanizer`](https://github.com/blader/humanizer).

## 📄 Transcript in, summary out

![A transcript, and the summary written from it](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/meeting-notes-summary.png)

Left is what the recorder gives you: timestamps, names and a conversation with no structure. Right
is what lands in `summaries/`: a TLDR, the decisions written as decisions, and action items with a
name and a timeline on each.

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install meeting-notes@ai-toolkit-public
```

## 🌐 Claude Web

Build the zip with `scripts/package-plugin.sh meeting-notes` and upload it in
**Customize → Plugins**. Upload or paste the transcripts instead of a `rec/` folder. claude.ai has
no subagents, so the skill summarizes one transcript at a time and gives back each summary as a
file.

If the [`humanizer`](https://github.com/blader/humanizer) skill is installed, the skill sends it
the files where the tell check finds issues. Without it, everything works fine.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
