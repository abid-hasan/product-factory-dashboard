# Stack — <App name>

## Summary (in the user's language — the user approves the stack from this)
- Parts of the product: <e.g. a phone app and a server>
- What each is built with, and why, in plain words:
- What was considered and not chosen:
- What you need to install on this computer:
- Accounts you will need later (store, hosting, services):

## Components

### <component name, e.g. mobile>
- Platforms: <android, ios>
- Folder: <. | apps/mobile>
- Language and framework: <…> — why: <tied to PRD/platforms> · alternative: <…> — lost because <…>
- State / data layer:
- Storage or database:
- Theme system (where DESIGN tokens go):
- i18n:
- Talks to: <api at http://localhost:8000 in dev, env var name in release>

Commands (exact; the team uses only these):

| Step | Command | Notes |
|---|---|---|
| create | | run once by the architect |
| install | | |
| lint / analyze | | zero errors |
| type check | | zero errors, if the language has a separate step |
| debug build — <platform> | | artifact path: (one row per platform) |
| run for QA | | URL / port, or app id + how to launch |
| release build | | output path: |

<repeat the block for every component>

## How the components fit
<repo layout tree, API style, base URL per environment, auth flow if any>

## Tools this computer needs
| Tool | Version command | Status |
|---|---|---|
| | | installed <version> / missing |

## Hosted services
| Service | Why | In dev and QA | User must create |
|---|---|---|---|
| | | local emulator / stub / not needed | account, keys, … |
