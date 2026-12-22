# ThermalSense brand guidelines v1.0

> Last updated: 1 December 2026
> Status: in use on the map app (`/`) and the landing page (`/about`)
> Tokens: [`frontend/src/theme/brand.css`](../frontend/src/theme/brand.css) holds the primitives. Change a colour there and here together.

## Quick reference

| Element | Value |
|---------|-------|
| Primary Color | #1554F0 |
| Secondary Color | #0A1A3F |
| Accent Color | #FF7A1A |
| Primary Font | Archivo (variable, with the width axis) |
| Data Font | B612 Mono (figures only) |
| Voice | Bold, short, sourced |

The idea in one line: **the brand wears the product's colours.** Cobalt is a clear thermal day, navy is the night, and the heat ramp is the map's own scale, the one every heatmap cell is drawn with.

---

## 1. Colour palette

### Primary colours

| Name | Hex | RGB | Usage |
|------|-----|-----|-------|
| Cobalt | #1554F0 | rgb(21,84,240) | The brand colour. Primary buttons, the cover and market sections, links on light |
| Cobalt light | #5B92FF | rgb(91,146,255) | Cobalt on navy: links, focus rings, accents in dark mode |
| Navy | #0A1A3F | rgb(10,26,63) | Ink on light; the page in dark mode |
| Night | #050E26 | rgb(5,14,38) | Night sections, the map's backdrop, the simulation ground |

### Heat colours: warm means lift, and nothing else

| Name | Hex | RGB | Usage |
|------|-----|-----|-------|
| Sun | #FFD23F | rgb(255,210,63) | Energy figures on cobalt; highlights (large or bold type only on cobalt) |
| Orange | #FF7A1A | rgb(255,122,26) | A surface: the call-to-act section; navy text on it |
| Orange light | #FF8A3D | rgb(255,138,61) | Lift on dark backgrounds |
| Red | #D42E12 | rgb(212,46,18) | Lift on light backgrounds |

### The heat ramp (the map's scale)

Copied from `services/thermalColor.js`; the map legend and the landing page draw it from `--ts-heat-0..3`.

| Stop | RGB | Meaning |
|------|-----|---------|
| 0 | rgb(20,120,255) | low probability |
| 1 | rgb(20,255,255) | |
| 2 | rgb(255,255,0) | |
| 3 | rgb(255,25,0) | highest probability |

### Neutral palette (navy scale)

| Name | Hex | Usage |
|------|-----|-------|
| Navy 800 | #12275A | Panels in dark mode |
| Navy 700 | #24396E | Rules and borders in dark mode |
| Navy 500 | #5A6B92 | Muted text on light |
| Navy 400 | #8FA3D1 | Muted text on dark |
| Navy 300 | #BFCDEE | Body text on dark |
| Navy 200 | #D3DCEF | Rules and borders on light |
| Navy 50 | #F4F7FD | The page on light |
| Snow | #F2F6FF | White text on navy |

### Signal colours (map app)

| State | Dark | Light | Usage |
|-------|------|-------|-------|
| OK | #6FD39A | #157347 | Model loaded, a fit accepted |
| Warning | #F2B25C | #9C5208 | Fallback weather, a stale layer |
| Error | #FF7F78 | #B42318 | Request failed |

### Accessibility

- Navy on Navy 50: 16:1. Snow on Navy: 15:1.
- White on Cobalt: 5.9:1 (AA). Cobalt light on Navy: 5.7:1 (AA).
- Navy on Orange: 6.5:1 (AA). Red on white: 5.0:1 (AA).
- Sun on Cobalt: 4.1:1, so only for large or bold figures (AA-large).
- Colour never carries meaning alone: every heat colour sits beside a number or a label.

---

## 2. Typography

| Role | Face | Notes |
|------|------|-------|
| Display | Archivo, width 118–125%, weight 260 (thin) or 800 (bold) | Headlines pair one thin line with one bold line |
| Body | Archivo, width 100%, weight 400–560 | 16–17 px body, line height 1.6 |
| Figures | Archivo tabular, or B612 Mono | B612 Mono is the face Airbus commissioned for cockpit displays. It has **no ğ, ş or İ**: never set Turkish text in it, and set decimals with a comma in the tabular sans instead |

- Sentence case everywhere. No tracked capitals for labels: they read as a template, and Turkish uppercasing turns product names into "WİNDY".
- Headlines are one-line claims. Body copy is one or two sentences.

---

## 3. Logo

The mark is `BrandMark` in `frontend/src/components/Icons.jsx`: a variometer dial with a glider above it. The favicon in `index.html` and `about.html` is the same drawing.

| Variant | Use |
|---------|-----|
| Cobalt light (#5B92FF) on Navy (#0A1A3F) | Favicon, dark surfaces |
| Cobalt (#1554F0) on light | Header on light pages |
| White on Cobalt | Cobalt sections |

- Keep clear space of half the mark's height on every side; minimum size 16 px.
- Do not recolour it in heat colours (warm means lift), stretch it, or put it on the heatmap.

---

## 4. Voice and tone

### Personality

| Trait | We are | We are not |
|-------|--------|------------|
| Bold | One-line claims: "Termallerle iki kat uzun uçun." | Hedging every sentence |
| Short | One or two sentences per block | Paragraphs of caveats |
| Sourced | Every number has a source or is labelled a target | Claiming what we have not measured |
| Civil first | Pilots, then public bodies, then dual use | "Defence is our main target" |

### Rules that bind every edit

The full list is at the top of `frontend/src/landing/strings.js`. The short version:

- We make software, not aircraft. The market is aviation software.
- "Alçak irtifa sabit kanatlı İHA" (or at least "sabit kanatlı İHA"), never a bare "İHA".
- Flight **duration**, never range. No diverting from the mission for a thermal.
- "Twice as long" is a claim about thermals, inside the published range (1.6×–4.3×), with the note beside it. Never write that ThermalSense itself doubles flight time before the field trial measures it.
- Organisations we name are ones we want to talk to. Never imply a partnership.
- Turkish first, natural and plain: short sentences, active voice.

### Tone by context

| Context | Tone | Example |
|---------|------|---------|
| Landing page | Bold, minimal | "Bedava enerji havada." |
| Map app | Plain, instructional | "Haritada bir noktaya tıklayın." |
| Evidence and appendix | Exact, with intervals | "0,570 [0,539–0,601]" |
| Errors | What happened and what to do | "Sunucuya ulaşılamadı. Sayfayı yenileyin." |

---

## 5. Imagery

- The product is the imagery: the heatmap, the heat strip, the blind-search-against-a-map figure, the 3D view. No stock photos.
- The map's satellite tiles stay dark in both themes, and so do the controls drawn on them.
- An illustration is labelled as one ("Canlandırma, canlı veri değil").

---

## 6. Design components

### Section tones (landing page)

| Tone | Background | Ink | Used for |
|------|-----------|-----|----------|
| page | Navy 50 / Navy | Navy / Snow | Most sections |
| sky | Cobalt | White | The cover, the market |
| night | Night | Snow | How the product works live, milestones |
| heat | Orange | Navy | The call to act |

A tone only redefines the semantic tokens, so a new section picks a tone and needs no colours of its own.

### Buttons

| Property | On page / night | On sky | On heat |
|----------|-----------------|--------|---------|
| Primary fill | Cobalt | White | Navy |
| Primary text | White | Cobalt | Orange |
| Secondary | Hairline border in ink | Same | Same |

The map app's primary button is cobalt in both themes.

### Radius and rules

- Controls 3–4 px, panels 4–6 px. Nothing pill-shaped.
- Structure is a 2–3 px rule over a panel, not a shadowed card.

---

## Changelog

| Version | Date | Change |
|---------|------|--------|
| 1.0 | 1 Dec 2026 | First guidelines: cobalt, navy and the map's heat ramp, shared by the map app and the landing page through `theme/brand.css` |
