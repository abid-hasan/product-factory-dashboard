# Design language — <App name>

## Summary (in the user's language — the user approves from this)
- Look and feel:
- Main colours and fonts:
- What we learned from which apps, and where we are our own:

## Mockups
`docs/product/design/mockups/` — one HTML + PNG per key screen, plus the main screen in dark mode:
| File | Screen | Platform / size |
|---|---|---|

## Principles (3–5, each with a "so we do X, not Y")

## Tokens
### Colour (light / dark) — role-based names: primary, onPrimary, surface, surfaceVariant, outline, error, success …
### Typography — family per script (Latin, Bangla, …), scale: display, title L/M/S, body L/M/S, label
### Spacing — 4-pt scale
### Radius, elevation, borders
### Motion — durations and curves; what animates and what never does

## Components
For each: anatomy, sizes, states (default, pressed, focused, disabled, error, loading), light + dark.
Buttons · inputs · list rows · checkbox/complete control · chips · sheets · dialogs · snackbars · empty states · navigation.

## Screens (every P0 screen)
For each: purpose, layout top → bottom, components used, empty/loading/error states, primary action.

## Responsive and platform rules
Only for platforms in IDEA.md.
- Phone, tablet, desktop window and browser breakpoints and what changes at each.
- Desktop and web: keyboard shortcuts and focus, hover states, window min size, right-click menus where natural.
- Per OS: what adapts (back gesture, date pickers, haptics), what stays brand-consistent.

## Accessibility
Contrast AA minimum, touch targets ≥ 44 pt / 48 dp, keyboard focus visible, screen-reader labels, text scaling to 200 %.

## Icon
App icon concept; `docs/product/assets/icon.svg`.
