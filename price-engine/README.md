# Bundled Price Checker

Yogiz POE2 Overlay builds the original Exiled Exchange 2 source at the tag and exact commit recorded in `price-engine-pin.json`, from https://github.com/Kvan7/Exiled-Exchange-2. The source is MIT licensed; the original license is included in the packaged runtime.

The renderer, item parser, stat database, official trade client and rate limiter are upstream code. The patch script changes branding, settings isolation, lifecycle, updates and shortcut scope. It does not replace pricing calculations or change trade rate limits. The bundled Electron process is an internal component, not a separate application installation. Its settings are stored locally in price-engine-settings, not uploaded. The parent manages startup and shutdown. Existing upstream installations are not modified; close them before testing to avoid shortcut conflicts.

Build prerequisites: Windows, Node 24, Python, Git and network access to the pinned upstream repository and npm dependencies. Run price-engine/build.ps1 in CI. The resulting archive is included in the normal Yogiz installer. No third-party installer is downloaded at runtime.

Validation before release: confirm CI compiles both upstream projects, packages the Windows runtime and builds the installer. On Windows with POE2, check launch and shutdown, Ctrl+D and Ctrl+Alt+D, league selection, currency/unique/rare item parsing, modifier filters, official trade results and cooldown handling, and feature disabling. Verify that notes and other settings remain unchanged. Do not claim in-game validation until it has actually been performed.

The upstream renderer remains an Electron overlay window, rather than a Qt widget. Some upstream UI labels may remain. The installer will be larger due to the embedded runtime.

## Automatic upstream updates

The release workflow checks GitHub's latest stable Exiled Exchange 2 release every three hours (minute 17, UTC). It ignores older versions and prereleases, resolves the new tag to an exact commit, and stages a candidate manifest. Source patches must match exactly and all existing build checks must pass before publishing a Yogiz release. A failed build leaves the last published installer and approved source pin unchanged. GitHub schedules may be delayed. Build success is not proof of in-game compatibility.

The installer stages each new pricing runtime in a separate versioned directory and preserves local pricing settings. Old runtime directories remain on disk. The normal Yogiz startup updater installs the new combined release; no independent upstream updater runs.
