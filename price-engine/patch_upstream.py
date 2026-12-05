"""Adapt pinned upstream source for the bundled Yogiz price-check component."""
from pathlib import Path
import sys

root = Path(sys.argv[1])

def patch(file, old, new):
    p = root / file
    text = p.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise RuntimeError(f"Upstream changed: {file}: {old[:100]}")
    p.write_text(text.replace(old, new), encoding="utf-8")

patch("main/electron-builder.yml", 'productName: "Exiled Exchange 2"',
      'productName: "Yogiz POE2 Overlay Price Checker"\nappId: "com.yogiz.poe2.pricechecker"')
patch("main/src/main.ts", 'if (!app.requestSingleInstanceLock()) {', '''// Managed by the Yogiz parent; keep upstream configuration separate.
const yogizData = process.env.YOGIZ_PRICE_DATA;
const yogizParent = Number(process.env.YOGIZ_PRICE_PARENT);
if (!yogizData || !Number.isInteger(yogizParent) || yogizParent <= 0) {
  app.exit(1);
}
if (yogizData) app.setPath("userData", yogizData);
app.setName("Yogiz POE2 Overlay Price Checker");
setInterval(() => {
  try { process.kill(yogizParent, 0); }
  catch { app.quit(); }
}, 1500).unref();

if (!app.requestSingleInstanceLock()) {''')
patch("main/src/AppTray.ts", 'Exiled Exchange 2 v${app.getVersion()}'.replace("\\$", "$"),
      'Yogiz POE2 Overlay | Price Checker (upstream ${app.getVersion()})'.replace("\\$", "$"))
# Parent installer manages updates. Never let the embedded runtime install an upstream release.
patch("main/src/AppUpdater.ts", 'autoUpdater.quitAndInstall(false);',
      '// Updates are managed by Yogiz POE2 Overlay.')
patch("main/src/AppUpdater.ts", 'await autoUpdater.checkForUpdates();',
      'this.info = { state: "update-not-available", checkedAt: Date.now() };')
patch("main/src/AppUpdater.ts", 'autoUpdater.autoDownload = !process.env.PORTABLE_EXECUTABLE_DIR;',
      'autoUpdater.autoDownload = false;')
patch("renderer/src/web/Config.ts", 'shortcuts: actions,',
      '''shortcuts: actions.filter(({ action }) =>
      action.type === "toggle-overlay" ||
      (action.type === "copy-item" && action.target === "price-check")
    ),''')
patch("renderer/src/web/Config.ts", 'stashScroll: config.stashScroll,', 'stashScroll: false,')
patch("renderer/src/web/Config.ts", 'readClientLog: config.readClientLog,', 'readClientLog: false,')
patch("renderer/src/web/Config.ts", 'libraryAlpha: config.enableAlphas && config.alphas.includes("library"),', 'libraryAlpha: false,')
patch("renderer/src/web/Config.ts", 'restoreClipboard: false,', 'restoreClipboard: true,')
patch("renderer/src/web/Config.ts", 'hotkey: "F5",', 'hotkey: null,')
patch("renderer/src/web/Config.ts", 'hotkey: "F9",', 'hotkey: null,')
print("Pinned upstream adaptation complete.")
