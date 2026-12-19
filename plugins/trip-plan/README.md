# 🗺️ trip-plan

trip-plan turns a list of places and dates into a day-by-day itinerary, ordered around opening
hours, travel time and fixed bookings. It can also review a plan you already have. You get the
result two ways: a Markdown plan you can edit, and an app you install on your home screen that
works with no signal.

## 🎬 Demo

A real run: trip-plan reads its skill first, flags the New Year closures that change two weeks in
Tokyo, asks what matters before the draft, then writes the 14-day itinerary as an artifact.

![trip-plan demo](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/trip-plan-demo.png)

## ⚙️ How it works

![How trip-plan works](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/trip-plan-how-it-works.png)

Four phases: create → review → deliver → revise. On a new trip they run in order, but each one
works on its own, so the skill starts at the phase the request asks for.

- **Create** builds the itinerary in layers, since each layer limits the next: Fixed anchors first
  (timed tickets, trains, sunset, weekly closing days), then stops grouped by neighbourhood, ordered
  by walking distance, with a realistic dwell time for each. Options go in the time slot they belong
  to, each with one line on what the place is. On split days both travellers get an end time.
- **Review** checks a plan you already have against the same rules and says plainly what's broken
  (e.g. a stop on its closing day, a dinner you arrive at 27 minutes late), then ranks cuts by
  regret.
- **Deliver** locks the plan and gives you both artifacts. A feasibility check turns "this day looks
  tight" into a calculation. A privacy scan runs *inside* the build and refuses a file with a
  booking reference or a door code. It masks the value even in its own report.
- **Revise** makes each new version from exact edits with `edit_plan.py`. It refuses an edit that
  matches twice and reports any link that went missing. Markdown plans stay at 65,536 bytes or less,
  the largest `.md` file Telegram opens.

## 📱 What you get: Markdown, then an app

![The Markdown plan, and the app built from it](https://raw.githubusercontent.com/dmitry-do/ai-toolkit-public/main/docs/assets/trip-plan-itinerary.png)

One plan, two artifacts. **The Markdown** is the version you edit, one section per day. **The app**
is the same plan built into a [Progressive Web App](https://web.dev/articles/what-are-pwas): One
self-contained file that installs to a home screen, opens full screen, works offline, opens on
today's card and folds away the stops you've already passed.

## 📦 Install in Claude Code

```
/plugin marketplace add dmitry-do/ai-toolkit-public
/plugin install trip-plan@ai-toolkit-public
```

## 🌐 Claude Web

Build the zip with `scripts/package-plugin.sh trip-plan` and upload it in **Customize → Plugins**.
All three phases work there, build and deploy included. If a shell can run Wrangler, the skill
deploys the built folder and reads back the live URL. If not, it gives you `dist.zip` to drop on
[Cloudflare Drop](https://www.cloudflare.com/drop/) yourself.

The plugin bundles the [Cloudflare API connector](https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/)
(`https://mcp.cloudflare.com/mcp`). Sign in to Cloudflare through it once, and the skill deploys
through it first, no shell needed. The app goes to your own account as a Worker on `workers.dev`.
The link doesn't expire, and a redeploy updates the app that's already on your phone.

N.b. The "Cloudflare Developer Platform" connector in claude.ai's directory is the older Workers
Bindings server. Cloudflare deprecated it and it can't upload a Worker, so the skill skips it.

If the bundled connector doesn't show up, add it yourself:

- In claude.ai: **Customize → Connectors → Add custom connector**, with
  `https://mcp.cloudflare.com/mcp` as the URL
- In Claude Code, run:

  ```bash
  claude mcp add --transport http cloudflare-api https://mcp.cloudflare.com/mcp
  ```

Until one of them is connected, the skill tells you once and publishes through Wrangler or
Cloudflare Drop.

Mine, MIT-licensed (see the root [LICENSE](../../LICENSE)).
