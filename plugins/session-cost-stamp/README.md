# 🧾 session-cost-stamp

session-cost-stamp writes the worked time, context % and dollar cost into the session title. You
see it in the sessions list and on `--resume`, and it stays in the transcript file for good.
Without it, the record of what a session cost usually goes away when the session ends.

## 🎬 Demo

The statusLine renders and stashes the stats → the stash contents → the hook reads them at session
end → the title that comes out.

![session-cost-stamp demo](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/session-cost-stamp-demo.png)

## ⚙️ How it works

![How session-cost-stamp works](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/session-cost-stamp-how-it-works.png)

- Claude Code gives the cost and context figures only to the **statusLine**, so on every render it
  saves them to a small stash file.
- The **`SessionEnd` hook** has no cost data of its own. At session end it reads the stash and
  appends a native `ai-title` entry, which becomes the session title. It's the same kind of entry
  Claude Code writes itself, so it can't corrupt the transcript.
- After the stamp, the stash is deleted. A second stamp replaces the bracket instead of adding one
  more, so a session that ends twice still has only one.

The `$` and context % match the Claude Code UI exactly: They're the UI's own values.

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install session-cost-stamp@ai-toolkit-public
```

Then run **`/reload-plugins`** (or restart): Hooks work only after a reload.

The plugin also needs a **statusLine that stashes the live stats** for the hook to read (Claude
Code doesn't let a plugin provide one). Copy the bundled `statusline.sh`, or paste the stash block
from the skill into the statusLine you have. With no stash, the hook exits quietly and stamps
nothing.

## 🌐 Claude Web

Not applicable: claude.ai has no local statusLine or transcript file.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
