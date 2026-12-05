# Bundled Price Checker

Yogiz POE2 Overlay builds the original Exiled Exchange 2 source at tag v0.16.3, commit cca30662bf31eaf38bd711e2ec1a6b899a06c40e, from https://github.com/Kvan7/Exiled-Exchange-2. The source is MIT licensed; the original license is included in the packaged runtime.

The renderer, item parser, stat database, official trade client and rate limiter are upstream code. The patch script changes branding, settings isolation, lifecycle, updates and shortcut scope. It does not replace pricing calculations or change trade rate limits. The bundled Electron process is an internal component, not a separate application installation. Its settings are stored locally in price-engine-settings, not uploaded. The parent manages startup and shutdown. Existing upstream installations are not modified; close them before testing to avoid shortcut conflicts.

Build prerequisites: Windows, Node 24, Python, Git and network access to the pinned upstream repository and npm dependencies. Run price-engine/build.ps1 in CI. The resulting archive is included in the normal Yogiz installer. No third-party installer is downloaded at runtime.

Validation before release: confirm CI compiles both upstream projects, packages the Windows runtime and builds the installer. On Windows with POE2, check launch and shutdown, Ctrl+D and Ctrl+Alt+D, league selection, currency/unique/rare item parsing, modifier filters, official trade results and cooldown handling, and feature disabling. Verify that notes and other settings remain unchanged. Do not claim in-game validation until it has actually been performed.

The upstream renderer remains an Electron overlay window, rather than a Qt widget. Some upstream UI labels may remain. The installer will be larger due to the embedded runtime.
