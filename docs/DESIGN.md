# Design System: Lecture Search

## Overview

**North star: "The Dimmed Lecture Hall."**

The screen is a lecture hall with the lights down. The projected video is the only bright
thing in the room; everything else is cool blue-grey slate that recedes. The colour that
does appear is whiteboard marker, and each ink has one job: red circles where you are,
blue is what you press, green is what is done and what you can trust.

Built for one person: tired, ADHD, on a laptop at night, the app in a half-screen window
beside the problem-set PDF. Calm and dense rather than airy: one obvious action, the video
dominant, context as a single line, nothing that moves unless the user caused it.
Rows never move; only their marks change.

It refuses the category default of a grey dashboard with one teal accent and equal-weight cards.

## Colors

A dim slate hall with three whiteboard-marker inks.

| Role | Color | Job |
|---|---|---|
| Marker Blue | `oklch(57% .17 258)` | the primary action, selected control |
| Marker Blue Ink | `oklch(78% .11 255)` | focus rings, selected tab, played time, links |
| Marker Red | `oklch(66% .19 25)` | "where you are", only — current part loop, playing clip border |
| Marker Green | `oklch(74% .13 158)` | done and trusted — checks, chapter background |
| Hall / Panel / Raise / Field | dark slate scale | page, sidebar, hover, inputs |
| Ink / Muted / Line | `oklch(94% / 75% / 36%)` | text, secondary text, hairlines |
| Screen | `oklch(10% .005 230)` | behind the video only |

**The One Job Rule.** Each marker ink means one thing. Red is never decoration and never
an error; blue is never a status; green never marks something clickable.
**The Only Bright Thing Rule.** No surface is lighter than Raise. The video is brightest.

## Typography

Heebo (self-hosted; Hebrew + Latin subsets), one humanist sans at a few weights.
Hierarchy from weight and colour (Ink vs. Muted), never size jumps. Tabular numbers
so times and counts don't jitter.

**The Weight Not Size Rule.** Emphasis = 600 weight or Ink on a Muted line, never bigger size.

## Layout

Two columns on wide windows: sidebar (22–27rem) + main column (task line → context strip →
player → actions → background → everything else under "More options").
Below 52rem: one column, video first at 16:9. Spacing: .25 / .5 / .75 / 1rem.
Time always runs left to right; Hebrew course content renders `dir="auto"`.

## Elevation & shape

Flat. Depth is tonal (Field < Hall < Panel < Raise) with hairline borders. One shadow:
a soft drop under the video only. 6px corners everywhere; signature shapes are drawn
(the red marker loop around the current part, the green marker check), not geometric.

## Components

- **Buttons:** Field fill, 1px Line border, 6px radius. One Primary (Marker Blue) per region max.
  Quiet buttons for secondary actions. 2px Marker Blue Ink focus outline.
- **Segmented controls:** real radio inputs under a 1px strip; checked cell = Marker Blue.
- **Homework parts:** fixed rows; finished = struck through with a 2px green line + marker check;
  current = inside the red marker loop (drawn once, ~0.38s). Count reads "X of N done".
- **Past exams:** folded under each week — questions solvable from that week first,
  "Later in the course" last, each with a muted "Requires: …" line. Questions only, never solutions.
- **Recordings:** table-of-contents rows; current recording underlined in red; chapters listed
  with LTR start times; summaries are tooltips only.
- **Player:** Video.js 10, default skin, self-hosted, accent Marker Blue Ink. Chapters become
  seek-bar segments; subtitle size is ours (Video.js has none): Small / Normal / Large / Huge.
- **Background block:** green-outlined, max 72ch — the chapter summary, describing the lecture,
  never the question. (Per-part generated backgrounds were reviewed and dropped as misleading.)

## Do / Don't

**Do:** keep the video brightest and largest; red only for "where you are", blue only for
acting,
green only for done/trusted; animate only on user action; respect `prefers-reduced-motion`;
keep text short — one context line + a short background.

**Don't:** card grids, cards inside cards, coloured side-stripe borders; a fourth accent;
emoji/Unicode icons (SVG line icons only); anything that moves/blinks/auto-advances unprompted;
more always-visible buttons; anything from official solutions; model-written claims about a part.
