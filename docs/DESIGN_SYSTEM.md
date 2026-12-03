# TideProof Design System

**Aesthetic Direction:** Urban Air–inspired scientific-editorial interface.  
Calm, understated, high-trust, and legible. Built for geospatial auditors, restoration scientists, and climate reviewers—not a flashy SaaS dashboard.

---

## 1. Visual Principles

- **Zero neon gradients:** No glowing buttons, no gradient text, no dark-mode cyber themes.
- **Zero flashy clutter:** No animated confetti, no floating promotional banners, no decorative illustrations.
- **Zero heavy drop shadows:** Elevation is communicated through crisp `1px` borders and subtle surface contrast, not `box-shadow` blur.
- **Generous whitespace:** Let maps, tables, and time-series charts breathe.
- **Data honesty:** Always pair metrics with sample sizes, units, and explicit uncertainty bounds.

---

## 2. Color Palette

### Surfaces & Borders
| Token | Hex | Usage |
|---|---|---|
| `bg-canvas` | `#F8FAFC` | Primary page background (light neutral slate) |
| `bg-surface` | `#FFFFFF` | Cards, side panels, drawers, table containers |
| `bg-subtle` | `#F1F5F9` | Table headers, secondary well backgrounds, hover rows |
| `border-default` | `#E2E8F0` | Crisp `1px solid #E2E8F0` card and divider borders |
| `border-strong` | `#CBD5E1` | Interactive input borders and active tab underlines |

### Typography
| Token | Hex | Usage |
|---|---|---|
| `text-primary` | `#0F172A` | Headings, primary values, claim titles |
| `text-secondary` | `#475569` | Labels, metadata, explanatory prose |
| `text-muted` | `#64748B` | Axis ticks, units, timestamps, footnotes |

### Brand & Accent
| Token | Hex | Usage |
|---|---|---|
| `accent-primary` | `#0F766E` | Restrained coastal teal for primary actions, active links, selected map outline |
| `accent-hover` | `#115E59` | Hover state for primary buttons/links |
| `accent-tint` | `#F0FDFA` | Subtle active row or selected pill background |

---

## 3. Semantic Verdict Status Pills

All 4 canonical verdicts use muted, accessible pill badges with `1px` borders and high-contrast text (WCAG AA+):

| Verdict | Background | Border | Text | Meaning |
|---|---|---|---|---|
| `CONSISTENT` | `#ECFDF5` | `#A7F3D0` | `#065F46` | Soft emerald — evidence aligns with claim |
| `CONTRADICTED` | `#FFF1F2` | `#FECDD3` | `#9F1239` | Soft terracotta/rose — evidence contradicts claim |
| `NOT YET VERIFIABLE` | `#FFFBEB` | `#FDE68A` | `#92400E` | Soft slate/amber — insufficient data window or quality |
| `DISPUTED` | `#F5F3FF` | `#DDD6FE` | `#5B21B6` | Soft muted violet — overlapping claims or conflicting signals |

---

## 4. Typography & Numeric Formatting

- **UI Font:** `Inter`, system sans-serif fallback (`-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`).
- **Monospace / Coordinates:** `JetBrains Mono` or `ui-monospace` for `claim_id`, `[lon, lat]` coordinates, and GeoJSON metadata.
- **Tabular Numerals:** Apply `font-variant-numeric: tabular-nums` (`tabular-nums` in Tailwind) to **all** metrics, percentages, areas (`ha`), priority scores, carbon ranges (`tCO2e`), and coordinates so columns align cleanly.

### Type Scale
- Page Title: `20px` / `1.25rem`, `font-semibold`, `tracking-tight`, `#0F172A`
- Section Heading: `14px` / `0.875rem`, `font-semibold`, `uppercase` or sentence-case with `#0F172A`
- Body / Explanation: `14px` / `0.875rem`, `leading-relaxed`, `#475569`
- Metric Hero Value: `24px` / `1.5rem`, `font-semibold`, `tabular-nums`, `#0F172A`
- Micro Label / Unit: `12px` / `0.75rem`, `font-medium`, `#64748B`

---

## 5. Layout, Map & Chart Guidelines

### MapLibre GL JS Canvas
- Use a calm, desaturated light basemap (e.g., Carto Positron / light vector style) so claim polygons and GMW baseline layers remain the focal point.
- **GMW Baseline Layer:** Muted teal-slate hatch or low-opacity fill (`#0F766E` at `12%` opacity, `1px` dashed `#0F766E` outline).
- **Claim Polygons:** Stroke and subtle fill mapped to verdict color; selected polygon receives a crisp `2.5px` `#0F172A` or `#0F766E` outline.

### Time-Series Charts (NDVI / MNDWI)
- **Claimed Plot:** Solid `#0F766E` (`2px` stroke).
- **Matched Control Twins Mean:** Dashed `#64748B` (`1.5px` stroke) with a subtle `#94A3B8` (`15%` opacity) IQR band.
- **Planting Year Marker:** Vertical `1px` dashed `#94A3B8` line with a clean label (`Planting: YYYY`).
- Minimal gridlines (`#E2E8F0`), no heavy chart backgrounds.
