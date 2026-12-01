---
name: Buzz browser workspace
colors:
  primary: "#b51c24"
  on-primary: "#ffffff"
  light:
    surface: "#f8f8f8"
    text: "#262626"
    muted: "#626262"
    border: "#d7d7d7"
  dark:
    surface: "#252525"
    text: "#eeeeee"
    muted: "#b5b5b5"
    border: "#505050"
typography:
  body:
    fontFamily: system-ui, sans-serif
    fontSize: 14px
    lineHeight: 1.5
rounded:
  control: 6px
spacing:
  small: 8px
  medium: 16px
motion:
  feedback:
    duration: 120ms
    timingFunction: ease-out
---

## Overview

The browser frame is a quiet extension of Buzz's native Qt application. Use the upstream red recording icon, neutral surfaces and compact desktop controls. Keep recordings and the transcription table visually dominant. This is a work tool, with no promotional cards or decorative dashboard statistics.

## Colors

Reserve red for Upload files and keyboard focus. Use neutral secondary controls. Prefer the operating system's light or dark scheme. GPU states combine clear text with color; color alone never communicates readiness or errors.

## Typography

Use the local system font. Brand text is 20px semibold; controls and explanations are 14px. Avoid external font requests. Keep action labels in sentence case.

## Layout

Maintain a compact header, with the Buzz identity at the left and grouped actions at the right. GPU status sits beside the actions and opens its existing explanation. On narrow screens, wrap controls without clipping their labels. The measured header height determines the desktop inset.

## Elevation & Depth

Use a thin separating rule below the header. Only floating explanations and dialogs receive a restrained shadow. Avoid glass effects and oversized cards.

## Shapes

Use modest rounded controls and the original upstream icon. Keep an SVG source and a transparent PNG export for Unraid's icon cache. Browser tab, native desktop messages and home-screen icons use raster exports of that same source; no build-time icon service is required.

## Motion & Micro-interaction

Use short color transitions for hover and focus. Respect reduced-motion preferences. Never animate the transcription desktop or delay button feedback.

## Voice & Content Strategy

Keep Upload files, Download transcripts, Back to main page and Diagnostics explicit. Startup messages explain what is happening and offer recovery. Do not claim that a GPU check proves the backend used by a particular job.

## Components

Preserve existing upload/download, navigation, startup and diagnostic behavior. Disabled actions remain visible. Keep keyboard focus obvious and dropdowns within the viewport. Reuse the existing file manager and its permission enforcement.

## Do's and Don'ts

Use local assets and the upstream MIT notice. Do not load remote fonts, trackers or third-party design scripts. Do not replace Buzz's desktop with a new application. Validate desktop and narrow layouts with public or synthetic content only.

Format reference: [Google DESIGN.md](https://github.com/google-labs-code/design.md). Upstream identity: [Buzz](https://github.com/chidiwilliams/buzz/tree/v1.4.5/share/icons).
