# Release prep (for pf-release)

Goal: when the user comes back, they only sign, upload, deploy and click submit. Everything else is
ready. You never upload, never deploy, never create signing keys or accounts, never write a password
or secret anywhere. Build commands come from `docs/product/STACK.md`; this file says what each
platform needs. Do only the sections for platforms in IDEA.md.

## App identity (any platform with a UI)
- The architect set the name, launcher icon and splash in the skeleton. Check them on every
  platform; fix anything missing the same way (render `docs/product/assets/icon.svg` to a
  1024×1024 PNG, then the stack's icon tool or resizing).
- Add what only the stores need: the 512×512 Play icon, the 1024×1024 App Store icon without alpha,
  the Play feature graphic (1024×500) and the Microsoft Store tiles, as the platforms in IDEA.md
  require.
- Version `1.0.0` (build number 1) in every component's manifest.

## Builds
Binaries (AAB, apps, installers, packages) go to `release/builds/`, which is gitignored and stays on
this computer. Deploy files (Dockerfile, compose, env lists, docs) go to `release/deploy/<component>/`
and are committed; build output inside it (`dist/`, `build/`) is gitignored. Device-related commands
follow the rules in `surfaces.md`.

| Platform | What to produce | Note |
|---|---|---|
| android | release AAB | If LOCAL.md gives a keystore path, wire it through a gitignored properties file with the path filled in and `CHANGE_ME` for every password — the user fills those in; otherwise leave the signing config ready but unsigned. Say which in RELEASE.md. |
| ios | release build without code signing | The user archives and signs in Xcode. |
| macos | release app, unsigned | Check sandbox entitlements match the features. The user signs and uploads via Xcode. |
| windows | MSIX or installer config | Build only on a Windows computer; otherwise make sure the config is complete so Windows only runs one command, and write that command in RELEASE.md. |
| linux | AppImage, deb or snap config | Build only on Linux; otherwise config + command, as for Windows. |
| web | production build (static output or server bundle) | Plus a `Dockerfile` when it needs a server; the list of environment variables; the hosting options that fit (static host vs Node host) with what each needs. |
| api | `Dockerfile`, `docker-compose.yml` (app + database), `.env.example` | Build the image when Docker is installed. Document migrations, the start command, health URL, required env vars, and CORS / allowed origins for the web app. |
| cli | the package for its ecosystem (npm, PyPI, crates, …) or per-OS binaries | Build what this computer can; write the publish and install commands in RELEASE.md and the install and usage section of the README. |

A build that fails: try one fix that stays in release config; otherwise record the error in
RELEASE.md and continue with the next platform.

## Store listings (`release/store/<store>/listing.md`)
Stores, only for platforms in IDEA.md: `play`, `app-store`, `mac-app-store`, `microsoft-store`
(and `snap` / `flathub` for linux if the PRD wants a store). Respect limits: Play title 30, short
description 80, full 4000. App Store name 30, subtitle 30, keywords 100 (comma-separated, no
spaces), promo text 170, description 4000. Microsoft Store description up to 10000. Write in every
IDEA language. Category, content rating answers, and a "What's new" for 1.0.

For `web`: `release/deploy/web/README.md` with the page title, meta description and social preview
text in every IDEA language instead of a store listing.

## Screenshots (`release/store/<store>/screenshots/`)
Use the drivers in `surfaces.md`. For iOS and macOS, which cannot be tapped from the command line,
get realistic data in through a debug-only seed (never in release builds); if that is not possible,
leave those screenshots as a to-do in RELEASE.md. Take them from the emulator, simulator or browser on the best-looking P0 screens with realistic
sample data (no lorem ipsum). Play: phone 1080×1920 or larger. App Store: 6.9" iPhone (1320×2868)
from the largest iPhone simulator. Mac: 2880×1800 or 1440×900 window capture. Web: 1440×900 and
390×844 for the social preview and README. 4–6 per store.

## In-app purchases
- Write the store setup into RELEASE.md: product ids, type (auto-renewing subscription for monthly
  and yearly in one subscription group, non-consumable for lifetime), suggested prices, trial,
  display names and descriptions in every IDEA language, and the paywall screenshot for review.
- List what the user must do first: the paid-apps agreement, tax and bank details (App Store
  Connect, Play Console), creating the products, and on Play uploading a build to a testing track
  before purchases work. Never create these yourself.

## Policy and forms
- `release/privacy-policy.md`: plain language, matches what the product really does (data stored
  where, accounts, no tracking unless it has it). Needs a public URL — say so in RELEASE.md.
- Draft answers for Play Data safety, Play content rating, App Store privacy nutrition label and
  age rating, each traced to the code (e.g. "no analytics SDK: grep shows none"). With an `api` or
  `web`, also list the personal data the server stores and where.

## `release/RELEASE.md`
Fill `templates/RELEASE.md`: one section per platform and per deployable component, with what is
ready, what the user must do (sign, create the store entry or hosting account, set env vars, host
the policy, upload, deploy, submit), and any build that failed. Keep only the sections that apply.
