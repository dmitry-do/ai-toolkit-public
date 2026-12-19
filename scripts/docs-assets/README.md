# docs-assets

Generates the two images that each plugin README has: the **How it works** diagram
(`docs/assets/<name>-how-it-works.png`) and the **Demo** animation
(`docs/assets/<name>-demo.gif`).

```bash
python3 scripts/docs-assets/build.py             # all plugins
python3 scripts/docs-assets/build.py trip-plan   # just one
```

Two plugins also have a **screenshot** of what they make: `docs/assets/trip-plan-itinerary.png` and
`docs/assets/meeting-notes-summary.png`. They come from `shots.py`, which needs Google Chrome:

```bash
python3 scripts/docs-assets/shots.py             # both
python3 scripts/docs-assets/shots.py trip-plan   # just one
```

All output goes to `docs/assets/`, never into a plugin: A plugin directory is downloaded on install
and uploaded as a skill, and an image that nothing reads at runtime doesn't belong in either. The
READMEs link the images by their public `raw.githubusercontent.com` URL, so the same file renders in
the private repo, in the public mirror and anywhere else a README is read.

The assets are committed, because GitHub renders them in the READMEs. The generator keeps them
editable: If a step in a workflow changes, you regenerate the picture instead of drawing it again.

## Files

| File | What it is |
| --- | --- |
| `build.py` | CLI. Checks glyph coverage, then writes both assets for each plugin. |
| `theme.py` | The shared palette and the two macOS system fonts (Helvetica, Menlo). |
| `diagram.py` | Block-and-arrow renderer: nodes at explicit coordinates, orthogonal edges, group frames. Draws at 2× and downsamples. |
| `terminal.py` | Terminal renderer: typing, in-place progress lines, soft wrap at the window width, and a single global palette so the GIF stays small. |
| `spec_diagrams.py` | One function per plugin: the diagram content. |
| `spec_demos.py` | One function per plugin: the demo script. |
| `shots.py` | Screenshots. Renders real files in headless Chrome and composes the captures with Pillow. Separate entry point because it needs Chrome. |
| `samples/` | The trip-plan week in the screenshot. Gitignored, see below. |

## Conventions

- **Demo output is real.** If a plugin ships a script, the lines in `spec_demos.py` are copied from
  a real run of it. The Claude turns around that output are the ones that the README's *How to use*
  section walks through. Don't invent output that the tool doesn't produce.
- **Glyph coverage is checked.** Helvetica has no `→` and Menlo has no `⏺`. Both render as a tofu
  box: invisible here, obvious on GitHub. `build.py` scans the spec files for non-ASCII characters
  and fails the build instead of shipping one.
- **Pillow only, Python 3.9.** Same limit as the bundled plugin scripts: It has to run on the macOS
  system interpreter, with no third-party drawing tools installed. `shots.py` adds one dependency,
  Google Chrome, since a screenshot of a real page needs a real browser.
- **The screenshots are of real files.** `shots.py` captures what's on disk, never a mockup.
  meeting-notes uses the plugin's own `examples/`, which is committed. trip-plan uses `samples/`,
  which is **not**: A week of itinerary is docs input, not a plugin fixture, so it's gitignored.
  The downside: `docs/assets/trip-plan-itinerary.png` is a committed artifact, not a reproducible
  one. To rebuild it, restore those three files first
  (`git log --diff-filter=D -- scripts/docs-assets/samples` finds the last version). `shots.py`
  tells you this instead of failing with an unclear error. It changes two things in a throwaway
  copy: It pins the clock, so the itinerary shows a day mid-trip and not a trip that hasn't
  started, and it applies the page's own light palette again, because Chrome inherits macOS dark
  mode. Nothing else changes, and the committed file is never touched.
- **All assets are at retina resolution, made three different ways:**
  - Diagrams: drawn at 4× and downsampled to 2×, since supersampling keeps the edges of line art
    clean
  - Demo frames: rendered at 2× natively, since a GIF can't be supersampled without smearing the
    type
  - Screenshots: captured at 3× and never resized. Browser text is already antialiased once, and a
    second resample is what made them look soft
- Sizes: diagrams ~230-410 KB, demos ~130-300 KB, the two screenshots ~580-690 KB. The full set is
  about 6 MB, all of it outside the plugins.
