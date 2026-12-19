# 🧹 deslop

deslop reworks a document in two passes: First it checks every claim against the source that the
document describes, then it makes the prose direct. Accuracy goes first, since there's no point in
polishing a sentence that says the wrong thing. The work runs on a bundled `claude-opus-4-8`
subagent, one document at a time, each in isolation.

## 🎬 Demo

A README checked against its skill: a wrong default fixed to match the code, a made-up figure
flagged and cut, and the teaser opening rewritten to start with the subject.

![deslop demo](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/deslop-demo.png)

## ⚙️ How it works

![How deslop works](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/deslop-how-it-works.png)

- **Pass 1: accuracy.** The subagent reads the source of truth (for a plugin README: `SKILL.md`,
  scripts, hooks and `plugin.json`), then goes through the document claim by claim and fixes what
  the source contradicts.
- **Pass 2: style.** When the content is true, it makes the prose direct: Subject first, no teaser,
  each point said once. Code blocks and real command output stay as they are.
- **It flags what it can't check and never invents.** A claim with no support in the source goes in
  the report, with no made-up number to fill the gap.
- **`humanizer` is an optional last step.** If it's installed, deslop can pass the text to it for a
  final cleanup of AI tells. Not required.

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install deslop@ai-toolkit-public
```

## 🌐 Claude Web

Build the zip with `scripts/package-plugin.sh deslop` and upload it in **Customize → Plugins**.
claude.ai has no subagents, so the skill runs both passes itself, one document at a time, on the
model you use. The `claude-opus-4-8` pin in `agents/deslop.md` works in Claude Code only.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
