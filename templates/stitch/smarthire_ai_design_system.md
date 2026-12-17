---
name: "SmartHire AI — Design System"
description: "Warm Ivory, Deep Charcoal, and Emerald Green SaaS design system for SmartHire AI's recruitment and resume intelligence platform."
---

## Overview

SmartHire AI is a precision-focused AI recruitment and resume analysis SaaS platform. The visual language pairs a **Deep Charcoal** (`#151B19`) and **Dark Forest** (`#1D2923`) persistent navigation shell with a calm, editorial **Warm Ivory** (`#F5F2E9`) content canvas and crisp **Pure White** (`#FFFFFF`) elevated cards. **Emerald Green** (`#18A878`) and **Mint Green** (`#A5E6C8`) anchor primary actions, active navigation states, progress indicators, and data visualizations. The aesthetic is modern, structured, and high-trust—eschewing generic blue SaaS tropes and decorative gradients in favor of typographic clarity, generous whitespace, and purposeful semantic color.

## Colors

The palette balances a dark charcoal navigation frame against a warm ivory workspace so long resume reviews and analytical comparisons remain comfortable to read.

- **Deep Charcoal (`#151B19`) & Dark Forest (`#1D2923`):** Anchors the sidebar navigation, authentication dark panels, and high-contrast headers.
- **Warm Ivory (`#F5F2E9`) & Pure White (`#FFFFFF`):** Forms the primary workspace background and card surfaces.
- **Emerald Green (`#18A878`) & Mint Green (`#A5E6C8`):** Reserved for primary CTAs, active navigation indicators, match rings, and key chart series.
- **Semantic Status:** Success (`#229B69`), Warning (`#E5A43B`), and Error (`#D95C5C`) communicate ATS pass/fail states, skill gaps, and form validation strictly—never decoratively.

```yaml
colors:
  deep-charcoal: "#151B19"
  dark-forest: "#1D2923"
  emerald-green: "#18A878"
  mint-green: "#A5E6C8"
  warm-ivory: "#F5F2E9"
  surface-card: "#FFFFFF"
  primary-text: "#202923"
  dark-mode-text: "#F5F2E9"
  muted-text: "#89968E"
  border-subtle: "#E3E8E2"
  primary: "#18A878"
  on-primary: "#151B19"
  primary-deep: "#006C4B"
  on-primary-deep: "#FFFFFF"
  primary-container: "#E6F4EA"
  on-primary-container: "#003825"
  secondary: "#1D2923"
  on-secondary: "#F5F2E9"
  surface: "#F5F2E9"
  on-surface: "#202923"
  surface-container-low: "#FAF8F2"
  surface-container: "#FFFFFF"
  surface-container-high: "#EFECE2"
  on-surface-variant: "#54615A"
  outline: "#E3E8E2"
  outline-strong: "#BCCAC1"
  success: "#229B69"
  on-success: "#222222"
  success-container: "#E6F4EA"
  on-success-container: "#003825"
  warning: "#E5A43B"
  on-warning: "#151B19"
  warning-container: "#FEF5E7"
  on-warning-container: "#5C3D0A"
  error: "#D95C5C"
  on-error: "#1D1D1D"
  error-container: "#FDECEC"
  on-error-container: "#620F14"
```

## Typography

**Manrope** drives display headings, page titles, and metric callouts with geometric clarity, while **Instrument Sans** handles all body copy, form labels, and table cells for crisp legibility. **Fragment Mono** formats ATS scores, keyword tags, and timestamps with `tabular-nums`.

```yaml
typography:
  display-lg:
    fontFamily: "Manrope"
    fontSize: 36px
    fontWeight: 700
    lineHeight: 44px
    letterSpacing: -0.75px
  display-lg-mobile:
    fontFamily: "Manrope"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Manrope"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 32px
    letterSpacing: -0.3px
  headline-md:
    fontFamily: "Manrope"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Manrope"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Instrument Sans"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Instrument Sans"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.3px
  mono-md:
    fontFamily: "Fragment Mono"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop screens use a persistent `260px` Deep Charcoal sidebar paired with a fluid main workspace (capped at `1360px` max content width) on Warm Ivory. On tablet and mobile viewports, the sidebar collapses behind a header toggle drawer, and multi-column grids stack cleanly to single-column. All spacing follows a strict `4px`/`8px` rhythm.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 32px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy is established primarily through surface contrast—white cards (`#FFFFFF`) resting on Warm Ivory (`#F5F2E9`) with crisp `1px` `#E3E8E2` borders and subtle ambient shadows (`0 1px 3px rgba(21, 27, 25, 0.04), 0 4px 12px rgba(21, 27, 25, 0.03)`). No heavy drop shadows, glassmorphism, or decorative glows.

## Shapes

Cards, modals, and containers use generous, consistent rounding (`12px`–`16px`) while buttons and inputs use `8px`–`10px` and status badges use full pill rounding.

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Interactions feel crisp and responsive without distracting animation. Hover transitions on buttons, table rows, and sidebar links resolve in `150ms` using `ease-out`; drawers and modals enter in `220ms`.

```yaml
motion:
  state-change:
    duration: 150ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone:** Clear, encouraging, analytical, and professional—like a senior technical recruiter or career coach.
- **Capitalisation:** Sentence case for headings, labels, and buttons; Title Case for navigation items and proper nouns.
- **Action labels:** Use outcome-oriented verb phrases (`Analyze Resume`, `Compare Candidates`, `Download Report`, `Rewrite Bullet Points`).
- **Numbers & Dates:** Use `tabular-nums` for all scores (`86/100`, `92%`), counts, and dates (`Dec 16, 2026`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
