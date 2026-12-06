# Release checklist — <App name> 1.0.0

Keep only the sections for platforms and components in this product.

## Google Play (android)
- [ ] AAB: `release/builds/...` (on this computer, not committed; signed: yes/no)
- [ ] Listing: `release/store/play/listing.md` · Screenshots: `release/store/play/screenshots/`
- [ ] Data safety answers (below) · Content rating answers (below)
- You: create the app in Play Console → upload to Internal testing → fill forms → submit

## Apple App Store (ios)
- [ ] Release build without code signing passed: `<command from STACK.md>`
- You: Xcode → Product → Archive → sign with Distribution → upload; App Store Connect entry; privacy label

## Mac App Store (macos)
- [ ] Release build passed · entitlements checked
- You: Xcode archive → sign → upload

## Microsoft Store (windows)
- [ ] Packaging config complete · You: on a Windows PC run `<command>`

## Linux
- [ ] Packaging config complete · You: on Linux run `<command>`; publish to <store> if wanted

## Command-line tool (cli)
- [ ] Package or binaries: `release/builds/...` (not committed) · install and usage in README
- You: create the registry account (npm, PyPI, …) → `<publish command>`

## Web
- [ ] Production build: `release/deploy/web/` · env vars: <list>
- [ ] Hosting options: <static host / Node host> and what each needs
- You: create the hosting project → set env vars → deploy → point the domain

## API server
- [ ] `Dockerfile` + `docker-compose.yml` + `.env.example` in `release/deploy/api/`
- [ ] Image built: yes/no · migrations: `<command>` · health URL: `<path>`
- You: create the server or hosting account and database → set env vars (secrets you generate) →
  deploy → run migrations → set the web/app base URL and CORS origins

## In-app purchases (subscription)
| Product id | Type | Price | Trial |
|---|---|---|---|
| <package>.premium.monthly | auto-renewing | | |
| <package>.premium.yearly | auto-renewing | | |
| <package>.premium.lifetime | non-consumable | | |
- You: sign the paid-apps agreement and add tax and bank details → create the products in App Store
  Connect and Play Console with these ids → upload a build to a Play testing track → test with a
  sandbox / license-tester account → submit the products with the app

## Hosted services
- You: create <service> account → put keys in env → replace the stub (where: <file>)

## Privacy policy
- [ ] `release/privacy-policy.md` — needs a public URL before any store submission

## Form answers (drafts, each traced to code)
### Play Data safety
### Play content rating
### App Store privacy label / age rating

## Failed or skipped
