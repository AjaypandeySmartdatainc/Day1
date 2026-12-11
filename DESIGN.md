---
name: smartData Booking Agent
description: Training demo of a tool-using booking agent, styled in the smartData brand.
colors:
  ink: "#1a202c"
  muted: "#4a5361"
  line: "#e2e5ea"
  line-strong: "#c9ced6"
  surface: "#ffffff"
  surface-2: "#f5f6f8"
  brand: "#d92029"
  brand-deep: "#b71c22"
  brand-soft: "#fdecec"
  brand-ink: "#8e1419"
  clinic: "#0f766e"
  clinic-deep: "#0b5f59"
  clinic-soft: "#e6f4f2"
  clinic-ink: "#0b4f4a"
  ok: "#15803d"
  ok-soft: "#ecfdf3"
  ok-ink: "#0e5a2b"
  err: "#b42318"
  err-soft: "#fef3f2"
  err-ink: "#8a1a12"
typography:
  display:
    fontFamily: "Poppins, ui-sans-serif, system-ui, sans-serif"
    fontSize: "clamp(2.25rem, 4.8vw, 3.75rem)"
    fontWeight: 700
    lineHeight: 1.08
    letterSpacing: "-0.03em"
  title:
    fontFamily: "Poppins, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 600
    lineHeight: 1.2
  body:
    fontFamily: "Poppins, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Poppins, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 500
  code:
    fontFamily: "ui-monospace, Cascadia Code, Consolas, monospace"
    fontSize: "0.875rem"
rounded:
  sm: "8px"
  md: "12px"
  lg: "16px"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "48px"
components:
  button-primary:
    backgroundColor: "{colors.brand}"
    textColor: "{colors.surface}"
    rounded: "{rounded.md}"
    size: "44px"
  button-primary-hover:
    backgroundColor: "{colors.brand-deep}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "44px"
    padding: "0 16px"
  chip:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "999px"
    height: "44px"
    padding: "8px 16px"
  confirmation:
    backgroundColor: "{colors.ok-soft}"
    textColor: "{colors.ok-ink}"
    rounded: "{rounded.md}"
    padding: "20px"
---

# Design System: smartData Booking Agent

## Overview
**Creative North Star: "The Open Workbench"**

The agent's work is laid out on the bench for everyone to see. Tool calls, their inputs and their outputs are content, not debug output, and the confirmed booking is the finished piece at the end of the bench. The surface is plain white so it projects well, the smartData red marks the brand and the primary action, and each sample business brings one accent of its own.

Rejected on purpose: gradients, glow, glass, emoji icons, eyebrow labels, cards nested in cards, and a border plus a wide soft shadow on the same box.

**Key Characteristics:**
- Flat surfaces separated by 1px lines and one tinted side panel; no decorative shadows.
- Poppins everywhere except code and data, which use the system monospace.
- One accent per surface: smartData red (landing, flower shop) or clinic teal.
- Every control is at least 44px tall and has hover, focus-visible, active and disabled states.

## Colors
A neutral ink-on-white base with a single active accent per surface.

### Primary
- **smartData Red** (#d92029): wordmark, flower-shop accent, primary buttons, user bubbles. Hover and pressed use **Deep Red** (#b71c22); text on a red tint uses **Red Ink** (#8e1419).

### Secondary
- **Clinic Teal** (#0f766e): the clinic's accent, in the same roles as red. Deep #0b5f59, tint #e6f4f2, ink #0b4f4a.

### Neutral
- **Ink** (#1a202c): body text and headings.
- **Slate** (#4a5361): secondary text; about 8:1 on white.
- **Line** (#e2e5ea) and **Strong Line** (#c9ced6): dividers and control borders.
- **Bench** (#f5f6f8): agent bubbles, code blocks, the bookings panel.

### Named Rules
**The One Accent Rule.** A surface shows one accent only, set by its `theme-*` class through `--accent`, `--accent-deep`, `--accent-soft` and `--accent-ink`.
**The Tinted Ink Rule.** Text on a coloured tint uses that hue's ink token, never grey.

## Typography
**Body and display:** Poppins (self-hosted by `next/font`). **Code and data:** the system monospace, for tool names, JSON and booking IDs only.

### Hierarchy
- **Display** (700, clamp 36–60px, 1.08, -0.03em): the landing heading only.
- **Title** (600, 24px): the chat header; 22px for card titles and confirmation headings.
- **Section** (600, 18px): sidebar headings and the wordmark.
- **Body** (400, 16px, 1.6): messages and copy; lead text at 18px.
- **Label** (500–600, 14px): buttons, chips, tool names, meta lines. Nothing renders below 14px.

## Layout
- The landing page is a 1040px left-aligned column with a two-up business choice grid (`minmax(300px, 1fr)`).
- The chat is a full-height two-column grid: the conversation, then a 360px bookings panel.
- Messages and the composer are capped at 820px and centred.
- Breakpoints: below 960px the panel moves under the chat and a "Bookings (n)" jump link appears. Below 600px the top bar and chat header compact.
- Heights use `dvh`, and only the message list scrolls.

## Elevation & Depth
Flat. There are no box shadows. Depth comes from 1px lines, the tinted bookings panel, and the green confirmation tint.

## Shapes
Radii are 8px (code blocks), 12px (controls, steps, bookings) and 16px (choices, bubbles, composer). Chips and counts are pills. Borders are always full; never a one-sided bar.

## Components
- **Choice card:** a business picker showing its icon, name, tagline and the real tool chain in code chips. Hover tints with the accent; pressed scales to 0.985.
- **Tool steps:** a bordered list headed "N tool calls". Each row shows a check or alert mark, a plain label, the tool name and a rotating chevron. The latest reply's steps start open.
- **Confirmation:** a green tint with a full border, a check-circle icon, a 22px "Appointment booked" / "Order placed" heading and a large monospace ID.
- **Composer:** a bordered field with an accent border and outline on focus. Send turns into Stop while the agent is working.
- **Buttons:** 44px tall. Secondary buttons are white with a strong border; ghost buttons are text only. Pressed scales to 0.97 over 160ms with `cubic-bezier(0.23, 1, 0.32, 1)`.

## Do's and Don'ts
### Do:
- **Do** take icons from `app/icons.tsx` (24px grid, 2px stroke).
- **Do** keep hover-only motion inside `@media (hover: hover) and (pointer: fine)`.
- **Do** keep colour and opacity changes under reduced motion and drop movement.
### Don't:
- **Don't** use emoji or unicode glyphs as icons.
- **Don't** put a label above a heading, or a coloured bar down one side of a box.
- **Don't** use `transition: all` or UI motion longer than 300ms. The landing heading reveal is the one exception, and it plays once per page load.
