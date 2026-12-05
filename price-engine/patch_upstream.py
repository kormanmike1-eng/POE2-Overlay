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

# Open the existing settings renderer in a regular window instead of trying
# to steal focus from the game. The same local server/config store is used.
patch("main/src/main.ts", 'import { app, systemPreferences } from "electron";',
      'import { app, systemPreferences, BrowserWindow } from "electron";')
patch("main/src/main.ts", 'import os from "node:os";',
      'import os from "node:os";\nimport * as yogizFs from "node:fs";')
patch("main/src/main.ts", '        tray.serverPort = port;', '''        tray.serverPort = port;
        const menuRequest = process.env.YOGIZ_PRICE_MENU_REQUEST;
        let settingsWindow: BrowserWindow | undefined;
        let openingSettings = false;
        if (menuRequest) {
          setInterval(async () => {
            if (openingSettings || !yogizFs.existsSync(menuRequest)) return;
            openingSettings = true;
            try {
              if (yogizFs.readFileSync(menuRequest, "utf8") !== "open") {
                yogizFs.unlinkSync(menuRequest);
                return;
              }
              if (settingsWindow && !settingsWindow.isDestroyed()) {
                settingsWindow.close();
              }
              const win = new BrowserWindow({
                title: "Yogiz POE2 Overlay | Price Checker Settings",
                width: 1000,
                height: 760,
                minWidth: 720,
                minHeight: 520,
                show: false,
                backgroundColor: "#202020",
                webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false },
              });
              settingsWindow = win;
              win.setMenu(null);
              win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
              win.on("closed", () => {
                if (settingsWindow === win) settingsWindow = undefined;
              });
              await win.loadURL("http://127.0.0.1:" + port + "/index.html#yogiz-settings");
              if (!yogizFs.existsSync(menuRequest)) {
                win.close();
                return;
              }
              win.show();
              win.focus();
              yogizFs.unlinkSync(menuRequest);
              yogizFs.writeFileSync(menuRequest + ".ack", "accepted");
            } catch (error) {
              if (settingsWindow && !settingsWindow.isDestroyed()) settingsWindow.close();
              logger.write("error [Yogiz settings] " + String(error));
              try {
                if (yogizFs.existsSync(menuRequest)) yogizFs.unlinkSync(menuRequest);
                yogizFs.writeFileSync(menuRequest + ".ack", "error");
              } catch {}
            } finally {
              openingSettings = false;
            }
          }, 200).unref();
        }''')
# Browser-mode settings must not become the recipient of game item-copy events.
patch("renderer/src/web/background/IPC.ts", 'new Sockette(\x60ws://\x24{window.location.host}/events\x60, {',
      'new Sockette(\x60ws://\x24{window.location.host}/events\x24{window.location.hash === "#yogiz-settings" ? "?yogiz-settings=1" : ""}\x60, {')
patch("renderer/src/web/background/IPC.ts", '    this.socket.send(JSON.stringify(event));',
      '    if (window.location.hash === "#yogiz-settings" && event.name === "CLIENT->MAIN::used-recently") return;\n    this.socket.send(JSON.stringify(event));')
patch("renderer/src/web/background/IPC.ts", '    return navigator.userAgent.includes("Electron");',
      '    return window.location.hash !== "#yogiz-settings" && navigator.userAgent.includes("Electron");')
patch("main/src/server.ts", '  if (req.url !== "/events") {',
      '  if (req.url !== "/events" && req.url !== "/events?yogiz-settings=1") {')
patch("main/src/server.ts", '  websocketServer.on("connection", (socket) => {\n    lastActiveClient = socket;',
      '  websocketServer.on("connection", (socket, req) => {\n    const settingsOnly = req.url === "/events?yogiz-settings=1";\n    if (!settingsOnly) lastActiveClient = socket;')
patch("main/src/server.ts", '      if (event.name === "CLIENT->MAIN::used-recently") {',
      '      if (settingsOnly && event.name === "CLIENT->MAIN::used-recently") return;\n      if (event.name === "CLIENT->MAIN::used-recently") {')
patch("main/src/server.ts", '      if (clients.size === 1) {',
      '      if (settingsOnly) return;\n      if (clients.size === 1) {')
patch("main/src/server.ts", '''    sendEventTo("last-active", {
      name: "MAIN->CLIENT::log-entry",
      payload: { message: logger.history },
    });''', '''    socket.send(JSON.stringify({
      name: "MAIN->CLIENT::log-entry",
      payload: { message: logger.history },
    }));''')
# Open the actual settings widget once its child setup has completed.
patch("renderer/src/web/overlay/OverlayWindow.vue", '    window.addEventListener("blur", () => {\n      nextTick(() => {',
      '    window.addEventListener("blur", () => {\n      if (window.location.hash === "#yogiz-settings") return;\n      nextTick(() => {')
patch("renderer/src/web/overlay/OverlayWindow.vue", '''        pushHostConfig();
      });
    });''', '''        if (window.location.hash === "#yogiz-settings") {
          nextTick(() => {
            const settings = widgets.value.find((w) => w.wmType === "settings");
            if (settings) show(settings.wmId);
          });
        } else {
          pushHostConfig();
        }
      });
    });''')
# The settings widget must be hidden before saveConfig, which refuses to save
# while an exclusive widget is visible. Preserve the upstream host update.
patch("renderer/src/web/settings/SettingsWindow.vue", '''        updateConfig(configClone.value!);
        saveConfig();
        pushHostConfig();

        wm.hide(props.config.wmId);''', '''        updateConfig(configClone.value!);
        wm.hide(props.config.wmId);
        saveConfig();
        pushHostConfig();''')

print("Pinned upstream adaptation complete.")
