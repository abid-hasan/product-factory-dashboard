# Platforms: where they build, how they are tested

The stack decides the commands; the platform decides the method. Every command below that says
"from STACK.md" comes from that component's section in `docs/product/STACK.md`.

## Which computer can do what

| Platform | Build and QA on | QA depth | Release output (see `release.md`) |
|---|---|---|---|
| `android` | macOS, Linux, Windows | interactive (tap, type, screenshot) | AAB + Play listing |
| `ios` | macOS only | launch smoke test | unsigned build + App Store listing |
| `macos` | macOS only | launch smoke test | unsigned app + Mac App Store listing |
| `windows` | Windows only | launch smoke test | MSIX / installer + Microsoft Store listing |
| `linux` | Linux only | launch smoke test | AppImage / deb / snap |
| `web` | any | interactive (click, type, screenshot, console) | production build + hosting checklist |
| `api` | any | interactive (real HTTP requests) | container + deploy checklist |
| `cli` | any | interactive (run commands on sample input) | package or binaries + install notes |

A platform this computer cannot build gets its code and packaging config ready, and the report says
which computer finishes it.

## Rules for every driver

- Never use a physical device. Every command that installs on or runs a device names the emulator
  or simulator: `adb -s <serial>`, `ANDROID_SERIAL=<serial>` for Gradle, `-d <id>` for Flutter and
  similar tools, `booted` for `simctl`. If a STACK.md command does not, add it.
- Use the debug build the orchestrator's gate produced (path in your brief). Build only when you
  were told there is none.
- Evidence goes to `docs/product/qa/<task-id>/` (not committed). Take a screenshot only at a step
  that checks something, and shrink it before looking at it — `sips -Z 1000 <file>` on macOS, or any
  image tool to at most 1000 px on the long side.
- QA helper scripts and sample files are not test files: keep them outside the repo, in
  `${TMPDIR:-/tmp}/pf-qa/<repo-name>/`.
- Stop every app, server, database and browser you started, except the Android emulator itself.
- If a tap or click missed because the driver picked the wrong element, retry (max 3) — that is not
  a product bug.

## android — interactive, via adb
- Use only the emulator serial from `docs/product/LOCAL.md`; `S=<serial>` below. If it is not
  recorded yet, boot the AVD, take the serial `adb devices` shows for it and write it there.
- If `adb devices` does not list it: `<Android SDK>/emulator/emulator -avd <AVD> -no-audio -no-boot-anim &`,
  then `adb -s $S wait-for-device` and wait until `getprop sys.boot_completed` is 1.
- `adb -s $S install -r <debug APK path>`, then launch:
  `adb -s $S shell monkey -p <app id> -c android.intent.category.LAUNCHER 1`
- Each step: `adb -s $S shell uiautomator dump /sdcard/ui.xml` and `adb -s $S exec-out cat /sdcard/ui.xml`
  to find the element by text or content-desc, tap the centre of its bounds with
  `adb -s $S shell input tap x y`, type with `input text`, wait ~1 s, judge from the dump text first
  and take a screenshot where the step checks something visual:
  `adb -s $S shell screencap -p /sdcard/s.png && adb -s $S pull /sdcard/s.png <file>`.
- Dark mode on screens the task changed: `adb -s $S shell cmd uimode night yes`, then back to `no`.

## ios — launch smoke test, via simctl
- `xcrun simctl boot "<iOS simulator from LOCAL.md>"` (ignore "already booted")
- `xcrun simctl install booted <simulator .app path>`, `xcrun simctl launch booted <bundle id>`,
  wait ~8 s, `xcrun simctl io booted screenshot <file>`
- PASS = opens to the expected first screen with correct layout; FAIL = crash, error screen,
  overflow or broken layout. Deeper flows are tested on android or web.

## macos, windows, linux — launch smoke test
- Start the app from its debug build path, wait ~8 s.
- PASS if the process is still running (`pgrep -f <name>`; on Windows `Get-Process`).
- Screenshot if the system allows it (`screencapture -x <file>` on macOS); a refused screenshot is
  "no screenshot", not a failure.
- Quit the app afterwards (`osascript -e 'quit app "<App>"'` on macOS, kill the process elsewhere).

## web — interactive, via a browser driver
- Start the dev server with the run command from STACK.md in the background and wait until its URL
  answers (`curl -sf <url>`). If the web app needs the `api` component, start that first.
- Driver, once per run: in `${TMPDIR:-/tmp}/pf-qa/<repo-name>/` run `npm init -y && npm i playwright`;
  launch `chromium.launch({ channel: 'chrome' })` when Google Chrome is installed, otherwise
  `npx playwright install chromium` and plain `chromium.launch()`.
- One short script per QA pass: go to the URL, find elements by visible text or role
  (`getByRole`, `getByText`), click and type as the QA steps say, screenshot the checking steps at
  phone width (390×844) and desktop width (1440×900). Collect console errors; any uncaught error is
  a FAIL.
- Dark mode on pages the task changed: a context with `colorScheme: 'dark'`.

## api — interactive, via HTTP
- Create a local `.env` from `.env.example` with throwaway dev values if there is none (it is
  gitignored). Recreate the dev database each pass (drop it, run migrations, seed) so a parked task
  cannot leave it in a strange state. Start the server with the commands from STACK.md and wait
  until the health URL answers.
- Each QA step is one real request with `curl -sS -i` (method, headers, JSON body). Save the request
  and the full response to `docs/product/qa/<task-id>/api-<step>.txt`.
- Check what the step expects: status code, body fields, and the unhappy paths the task names —
  missing auth is rejected, invalid input gets a clear 4xx, another user's data is not returned.
- Never point QA at a hosted or production server.

## In-app purchases (any UI platform)
- Never make a real purchase. Use only the test modes the architect set up: the StoreKit
  configuration on the iOS simulator and macOS, the debug fake store elsewhere.
- Check: the paywall shows the three plans with prices, buying in test mode unlocks Premium,
  restoring works after a reinstall or data clear, and a cancelled or failed purchase leaves the
  app usable with a clear message.

## cli — interactive, via the shell
- Install or run it the way STACK.md says (for example inside the project's virtualenv or with the
  package manager's run command). Put sample input files in `${TMPDIR:-/tmp}/pf-qa/<repo-name>/`.
- Each QA step is one command. Save the command, exit code, stdout and stderr to
  `docs/product/qa/<task-id>/cli-<step>.txt`, and check output files exist and look right.
- Check the unhappy paths the task names: bad arguments print usage and a non-zero exit code,
  missing input gives a clear message.
