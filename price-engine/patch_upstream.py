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

# The parent may request the existing overlay menu through a private, per-launch
# local file. No new network endpoint and no simulated game keystrokes.
patch("main/src/main.ts", 'import os from "node:os";',
      'import os from "node:os";\nimport * as yogizFs from "node:fs";')
patch("main/src/windowing/OverlayWindow.ts", '  private isOverlayKeyUsed = false;',
      '  private isOverlayKeyUsed = false;\n  private yogizAttached = false;')
patch("main/src/windowing/OverlayWindow.ts", '    if (hasAccess === false) {',
      '    this.yogizAttached = hasAccess !== false;\n    if (hasAccess === false) {')
patch("main/src/windowing/OverlayWindow.ts", '  toggleActiveState = () => {', '''  openFromYogiz = (): boolean => {
    if (!this.yogizAttached || !this.window || this.window.isDestroyed() ||
        this.window.webContents.isLoading() || !this.poeWindow.bounds ||
        this.poeWindow.bounds.width <= 0 || this.poeWindow.bounds.height <= 0) {
      return false;
    }
    this.isOverlayKeyUsed = true;
    this.assertOverlayActive();
    // The parent settings window may already have taken focus from the game.
    // In that case setting isActive=false does not emit an active-change event.
    this.handlePoeWindowActiveChange(false);
    return true;
  };

  toggleActiveState = () => {''')
patch("main/src/main.ts", '        tray.serverPort = port;', '''        tray.serverPort = port;
        const menuRequest = process.env.YOGIZ_PRICE_MENU_REQUEST;
        if (menuRequest) {
          setInterval(() => {
            try {
              if (!yogizFs.existsSync(menuRequest)) return;
              if (yogizFs.readFileSync(menuRequest, "utf8") !== "open") {
                yogizFs.unlinkSync(menuRequest);
                return;
              }
              if (!overlay.openFromYogiz()) return;
              yogizFs.unlinkSync(menuRequest);
              yogizFs.writeFileSync(menuRequest + ".ack", "accepted");
            } catch (error) {
              logger.write("error [Yogiz menu] " + String(error));
            }
          }, 200).unref();
        }''')

print("Pinned upstream adaptation complete.")
