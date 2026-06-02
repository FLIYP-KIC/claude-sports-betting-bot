---
name: fliyp-design
description: Use this skill to generate well-branded interfaces and assets for FLIYP — a personal sports-betting dashboard — either for production or throwaway prototypes/mocks/etc. Contains essential design guidelines, colors, type, fonts, assets, and UI kit components for prototyping.
user-invocable: true
---

# FLIYP design skill

Read the `README.md` file within this skill, and explore the other available files.

If creating visual artifacts (slides, mocks, throwaway prototypes, etc), copy assets out and create static HTML files for the user to view. If working on production code, you can copy assets and read the rules here to become an expert in designing with this brand.

If the user invokes this skill without any other guidance, ask them what they want to build or design, ask some questions, and act as an expert designer who outputs HTML artifacts _or_ production code, depending on the need.

## Quick orientation

- **`colors_and_type.css`** — all tokens (CSS variables). Link it from any new HTML file you create. It also imports Geist + Geist Mono from Google Fonts and styles base elements (h1–h4, p, .mono, .stat, .eyebrow).
- **`assets/`** — brand mark (lime), outlined mark, full lockup. Use them; don't redraw.
- **`preview/`** — the visual language reference. Open any card to see exactly how a piece of UI should look.
- **`ui_kits/dashboard/`** — drop-in React components (no build step; loaded via Babel inline). Reuse `Sidebar`, `Topbar`, `Card`, `StatTile`, `EquityChart`, `PickCard`, `BetLogTable`, `Pill`, `Button`, `Sport`, `Icon` rather than rewriting them.

## Aesthetic in one paragraph

Dark-first, near-black surfaces with two raised tiers and occasional glass panels. Geometric sans for chrome (Geist), monospace for every number (Geist Mono, with tabular figures). Lime accent `#C6F24E` used sparingly — primary CTA, brand mark, big-edge highlight. Pos `#3DDC97` and neg `#FF5C5C` only on signed numbers and outcome pills. No emoji, no bubbly gradients, no decorative imagery. Density matters; this is a power tool. Animations are quiet (120–200ms ease-out, no bounces).

## Common moves

- **New stat tile** → `<StatTile label="…" value="…" tone="pos|neg" delta="…" sub="…" />`
- **Recommendation card** → `<PickCard pick={…} onPlace={…} onSkip={…} />`
- **Status chip** → `<Pill tone="pos|neg|warn|info|accent" dot>…</Pill>`
- **Sport monogram** → `<Sport code="NBA" />` (also NFL/MLB/NHL/EPL/WNBA/PGA/UFC)
- **Big number** → `<Stat size="xl" tone="pos">+14.2%</Stat>`
- **Glass panel** → `background: var(--bg-glass); backdrop-filter: blur(16px); border: 1px solid var(--line-2);`

## Hard rules

1. **All numbers use mono font** (`font-family: var(--font-mono)`) with `font-feature-settings: 'tnum'`.
2. **No emoji**, ever, in product UI.
3. **No invented colors** outside the token set in `colors_and_type.css`.
4. **Lime is a spice, not a sauce** — primary CTA, brand mark, big-edge moment. That's it.
5. **Signed deltas** always carry their sign: `+0.4u`, `-0.2u`, never bare `0.4u`.
6. **Empty/error states** stay specific and terse: `No bets logged for May 13.` not `Nothing here yet!`.
