# FLIYP Design System

A design system for **FLIYP** — a personal sports-betting dashboard for tracking a predictive model's picks, viewing training data, logging bets, and watching ROI in real time. Think Bloomberg Terminal energy with a modern, dark, glassy web-app finish.

> Audience: a single power user (the owner of the model). Density matters. Type signaling matters. Visual flourish should never get in the way of a number.

---

## Product context

FLIYP is a **personal analytics surface** with four primary jobs:

1. **Pick feed** — what is the model recommending right now (with confidence, edge, suggested stake).
2. **Model studio** — train, version, and inspect models. See features, weights, recent performance.
3. **Bet log** — every bet placed (manual + model), with status (pending / win / loss / push), payout, and ROI tracking.
4. **Data explorer** — the historical training corpus: games, props, lines, results — what the model is learning from.

Because it's a personal tool, the UI assumes high context: it shows numbers first, labels second.

## Sources & references

The system was assembled from these public references — explore them for deeper component patterns:

- **shadcn/ui** — https://github.com/shadcn-ui/ui — base component patterns (button, card, badge, table, input)
- **cult-ui** — https://github.com/nolly-studio/cult-ui — richer "premium feel" components
- **motion-primitives** — https://github.com/ibelick/motion-primitives — micro-interaction recipes
- **magicui** — https://github.com/magicuidesign/magicui — animated decorations (sparingly used)
- **react-bits** — https://github.com/DavidHDev/react-bits — animated components
- **prompt-kit** — https://github.com/ibelick/prompt-kit — chat / AI surfaces (potential future "ask the model" feature)
- **tweakcn** — https://github.com/jnsahaj/tweakcn — theme token philosophy
- **LottieFiles/dotlottie-web** — https://github.com/LottieFiles/dotlottie-web — runtime for any future Lottie illustrations

Nothing was lifted wholesale — these are conceptual references for how a polished dark-mode dashboard composes itself.

---

## Content fundamentals

FLIYP's voice is **terse, technical, second-person-implied** (since the user is talking to their own tool). Numbers and verbs do the heavy lifting.

**Casing**
- Headings: Sentence case (`Tonight's picks`, not `Tonight's Picks`).
- Labels / eyebrows: `UPPERCASE` with mono font and loose tracking (`EDGE`, `KELLY %`, `CLV`).
- Buttons: Sentence case verbs (`Place bet`, `Retrain`, `Export CSV`).
- Status pills: lowercase mono (`pending`, `won`, `lost`, `push`).

**Voice**
- Direct, no hedging. `Model is 64.2% on NBA spreads, last 30 days.` not `It looks like the model might be performing well…`
- Numbers before context. `+4.8u • 12-7-1 • +18.6%` then a label.
- No emoji. No exclamation points (this isn't a celebration app — it's an analytics surface).
- Imperative for actions: `Place`, `Skip`, `Adjust stake`, `Lock in line`.
- Avoid hype words: `crush`, `amazing`, `incredible`. Prefer concrete: `+3.2u over expected`.
- Empty states stay specific: `No bets logged for May 13.` rather than `Nothing here yet!`

**Tone examples**

| Don't | Do |
|---|---|
| 🎉 You won big tonight! | Won 4 of 5. Net +6.2u. |
| Click here to retrain your model | Retrain on last 90 days |
| Your performance is amazing! | YTD ROI +14.2% (n=312) |
| Loading your awesome picks… | Loading picks · n=8 |

**Numbers**
- Always tabular (mono font, `tnum` enabled) so columns line up.
- Currency: `$1,240` (no decimals when whole). ROI: `+14.2%` (signed). Units: `+4.8u`.
- Confidence: `64.2%` (one decimal). Odds: American (`-115`, `+240`) and decimal where shown (`1.87`).
- Always show the sign on a delta: `+0.4u`, `-0.2u`, never bare `0.4u`.

---

## Visual foundations

### Colors
A near-black base with two raised tiers (`bg-elev-1`, `bg-elev-2`) and **glass surfaces** for floating panels (popovers, toasts) using `backdrop-filter: blur(16px)` over `rgba(20,23,28,0.68)`.

| Token | Hex | Use |
|---|---|---|
| `--bg-base` | `#08090B` | Page |
| `--bg-elev-1` | `#0E1014` | Cards |
| `--bg-elev-2` | `#14171C` | Popovers, raised tiles |
| `--bg-elev-3` | `#1B1F26` | Row hover |
| `--bg-glass` | `rgba(20,23,28,0.68)` | Glass panels |
| `--fg-1` | `#F4F6F8` | Primary text & numbers |
| `--fg-2` | `#B8BDC5` | Body |
| `--fg-3` | `#7A828D` | Labels, metadata |
| `--fg-4` | `#4D545E` | Placeholder, disabled |
| `--accent` | `#C6F24E` | Brand — electric lime |
| `--pos` | `#3DDC97` | Win / positive ROI |
| `--neg` | `#FF5C5C` | Loss / negative ROI |
| `--warn` | `#FFB13D` | Pending / in-play |
| `--info` | `#5AB8FF` | Informational |

The lime is used **sparingly** — primary CTA, brand mark, key highlight only. Most numbers stay neutral white; pos/neg color only kicks in when a number is *signed* or *outcome-bound*.

### Type
- **Geist** (geometric sans, 400/500/600/700) — UI chrome, headlines, labels.
- **Geist Mono** (mono, 400/500/600) — all numeric readouts, code, keyboard shortcuts, eyebrow labels.
- Numbers always use mono with `font-feature-settings: 'tnum'` for column alignment.
- Display sizes hit 56px for hero stats; body is 14px (dense by design — this is a power tool, not a marketing page).

> **Font substitution note**: Geist is loaded from Google Fonts. If you're matching exactly to a Vercel-hosted Geist, the metrics are identical. JetBrains Mono is a fine swap for Geist Mono if needed.

### Spacing
Strict **4px base grid**: `4 · 8 · 12 · 16 · 20 · 24 · 32 · 40 · 56 · 72`. Cards use 24px internal padding, table rows are 44px tall (compact 36px option), section gaps are 32–40px.

### Backgrounds
- No marketing-style hero gradients, no hand-drawn illustrations, no photography in-app.
- The page is flat near-black. Depth comes from **elevation tiers + 1px hairlines + occasional glass blur**, not shadows.
- Charts use solid fills with `0.12` alpha gradient floors; never rainbow palettes — see `--series-1…6`.
- Subtle **dot-grid pattern** is available for empty-state panels and the auth screen, at 24px pitch, `rgba(255,255,255,0.04)`.

### Animation
- **No bounces**, no spring overshoots in chrome.
- All transitions use `cubic-bezier(0.16, 1, 0.3, 1)` (gentle ease-out) at 120–200ms.
- Numbers that change tick with a **300ms odometer roll** (mono character swap), not a fade.
- Hover transitions: 120ms. Modal/popover entry: 200ms with a 4px translate-y. Page transitions: opacity only, 200ms.
- Charts animate on load only (400ms ease-out, staggered series). They do *not* animate on data refresh — values update in place.

### Hover / press states
- **Hover** on buttons: background lightens by ~6% (e.g. `bg-elev-1` → `bg-elev-2`), no transform.
- **Hover** on rows: full-row tint of `bg-elev-3` plus border-left of `--accent` 2px (for selected/focused row).
- **Press**: scale(0.98) for 80ms, then release. Only on tactile elements (buttons, cards-as-buttons). Inputs and rows do *not* scale.
- **Focus**: 3px outer ring of `--accent-ring` (32% alpha lime), no offset.

### Borders
- Default border `--line-2` (10% white). Hover lifts to `--line-3` (16% white). Strong dividers use `--line-strong` (24%).
- Borders are 1px almost everywhere. Cards never have 2px borders.

### Shadows / glow
- `--shadow-1`: subtle (1px), for inputs and buttons.
- `--shadow-2`: card lift, used on hover.
- `--shadow-3`: modal / floating panel.
- `--glow-accent`, `--glow-pos`, `--glow-neg` exist for emphasis moments (e.g. a "BIG EDGE" pick getting a faint lime glow). Used sparingly.

### Transparency & blur
- **Glass** (`backdrop-filter: blur(16px)` + `--bg-glass`) is reserved for: floating toolbars over scrolling charts, the command palette, popovers/tooltips, the sticky header when the page is scrolled.
- Cards and rows are **opaque** — no see-through containers in primary content.
- The user's avatar + sidebar are opaque to keep the orientation chrome solid.

### Corner radii
- Inputs/buttons: `--r-md` (8px).
- Cards / panels: `--r-lg` (12px).
- Modals: `--r-xl` (16px).
- Pills / status chips: `--r-pill` (full round).
- Brand mark / logo container: `--r-md` (8px).

### Cards
- `bg-elev-1` background, `--line-2` 1px border, `--r-lg` radius, 24px internal padding.
- Optional header strip with a 12px eyebrow label and a 20px number/value.
- Hover (when interactive): border → `--line-3`, shadow → `--shadow-2`. Static cards do not lift.
- No drop shadows by default — depth is conveyed by the elevation tier alone.

### Layout
- Persistent left **sidebar** (240px) — primary nav, fixed.
- **Topbar** (56px) — page title, global search, account.
- Main canvas max-width: 1440px, centered, with 24px gutters.
- Grid system: 12 cols, 16px gutters at desktop. Stats tiles snap to 3/4/6/12 col widths.
- Tables are full-width within their card and can horizontally scroll on narrow viewports.

---

## Iconography

FLIYP uses **Lucide** (`https://unpkg.com/lucide@latest/dist/umd/lucide.js`) for the icon set — a clean, 1.5px stroke geometric library that matches the dashboard aesthetic. Lucide is CDN-loaded; we did not bundle the SVGs (the set is 1000+ icons; bundling all of them is wasteful).

> **Substitution flag**: If FLIYP eventually ships a bespoke icon set, replace `lucide` usages by swapping `<Icon name="…" />` references. The component wrapper insulates calls.

**Usage rules**
- All icons render at **16px** in dense UI (rows, buttons), **20px** in headers, **24px** in empty-state illustrations.
- Stroke width is always `1.75`. Color inherits from `currentColor` (so a button's icon picks up the button's text color).
- **No emoji** anywhere in product UI. Status is conveyed by icon + color + text, never by emoji.
- **No unicode symbols** as icons (no `✓`, `✗`, `→`). Use Lucide `check`, `x`, `arrow-right`.

**Sport icons** are an exception: we use small monogram chips (`NBA`, `NFL`, `MLB`, `NHL`, `EPL`) in mono font on a tinted background — leagues don't have free, legally-clean icon sets and an emoji ball would feel cheap.

**Logos**
- `assets/fliyp-logo.svg` — full lockup (mark + wordmark).
- `assets/fliyp-mark.svg` — mark only, light/lime fill.
- `assets/fliyp-mark-dark.svg` — mark only, dark outlined variant.

---

## Index — what's in this folder

```
README.md                  ← you are here
SKILL.md                   ← Claude Code / agent skill entrypoint
colors_and_type.css        ← all design tokens (CSS variables) + base type styles

assets/
  fliyp-logo.svg           full lockup
  fliyp-mark.svg           lime mark
  fliyp-mark-dark.svg      dark outlined mark

preview/                   ← Design System tab cards (foundations + components)
  colors-base.html         primary surfaces
  colors-text.html         text colors
  colors-semantic.html     status colors
  colors-series.html       chart series palette
  type-display.html        display + headings specimen
  type-body.html           body + labels specimen
  type-mono.html           mono numeric specimen
  type-scale.html          full type scale
  spacing.html             4px scale tokens
  radii.html               corner radii
  shadows.html             elevation system
  glass.html               glass/blur surfaces
  buttons.html             button variants
  inputs.html              form inputs
  badges.html              status pills + sport monograms
  cards.html               card patterns
  table-row.html           data table row anatomy
  stat-tile.html           stat readout tile

ui_kits/
  dashboard/
    README.md              what's inside
    index.html             interactive demo with click-through
    *.jsx                  modular components (Sidebar, Topbar, PickCard, BetLog, …)
```

> **Slides** are not included — the user opted out of a slide template.

---

## How to use this system

1. **Throwaway prototypes / mocks** — link `colors_and_type.css`, drop the React components from `ui_kits/dashboard/`, and you have a working FLIYP-looking screen in minutes.
2. **Production code** — port the CSS variables into your Tailwind/CSS-in-JS config. The token names map 1:1.
3. **AI / agent use** — the `SKILL.md` file is structured so Claude Code (or any compatible agent) can load this as a skill and build new FLIYP-branded UI on demand.

---

## Caveats

- Fonts are loaded from **Google Fonts** (Geist + Geist Mono). If you want self-hosted, drop `.woff2` files into `fonts/` and override the `@font-face` rules.
- The **logo is a placeholder** geometric mark — not the final FLIYP brand mark. Swap `assets/fliyp-logo.svg` when you have one.
- The system is **dashboard-only** — no marketing site, mobile app, or print extensions defined.
