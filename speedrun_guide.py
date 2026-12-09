"""Yogiz adaptation of Qutm campaign data (Apache 2.0; see SPEEDRUN_LICENSE.txt)."""
import json
import re
import threading
import time
import sys
from PySide6.QtGui import QFont
import urllib.request
from pathlib import Path
from html import unescape
from PySide6.QtCore import Qt, QTimer, Signal, QPoint
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QScrollArea, QCheckBox, QApplication, QSpinBox, QDialog, QFormLayout, QDialogButtonBox
from act_decoder_core import AreaLogWatcher, logged_area, resolve_area

ROOT = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/Vyary/qutm/main/src/assets/guide.json"

def validate(data):
    if not isinstance(data, dict) or "G1_4" not in data or len(data) > 2000:
        raise ValueError("Unexpected campaign data")
    for zone in data.values():
        if not isinstance(zone, dict) or not isinstance(zone.get("guide"), list):
            raise ValueError("Invalid zone")
        for group in zone["guide"]:
            if not isinstance(group, dict) or not isinstance(group.get("tasks"), list):
                raise ValueError("Invalid group")
            for task in group["tasks"]:
                if not isinstance(task, dict) or not isinstance(task.get("text"), str):
                    raise ValueError("Invalid task")
    return data

def plain(value):
    return unescape(re.sub(r"<[^>]*>", " ", str(value)))

class AlertPreview(QLabel):
    def __init__(self, owner):
        super().__init__("Test alert: drag me to your preferred position", None,
                         Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.owner = owner
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFont(QFont("Segoe UI", 12))
        self.setStyleSheet("QLabel {color:#ffff00;background:transparent;}")
        self.setCursor(Qt.SizeAllCursor)
        self.adjustSize()
        self.drag_offset = None
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.pos()
    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_offset)
    def mouseReleaseEvent(self, event):
        self.drag_offset = None

class SpeedrunGuide(QWidget):
    updated = Signal(object, str)
    def __init__(self, owner, titlebar):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.owner = owner
        self.setWindowTitle("Yogiz | Campaign Speedrun")
        self.setStyleSheet("QWidget{background:#202020;color:white} QPushButton{padding:5px}")
        self.resize(370, 320)
        self.data = {}
        for file in ("speedrun_guide.json", "speedrun_cache.json"):
            try: self.data = validate(json.loads((ROOT / file).read_text(encoding="utf-8")))
            except (OSError, ValueError): pass
        self.watcher = AreaLogWatcher()
        self.zone = ""
        self.previous = ""
        self.visited = set()
        self.busy = False
        self.alert_area = ""
        self.area_seconds = self.town_total = 0
        self.last_tick = time.monotonic()
        self.warned = set()
        layout = QVBoxLayout(self)
        layout.addWidget(titlebar(self, "Campaign Speedrun"))
        self.status = QLabel("Waiting for campaign area")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.alert = QLabel(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.alert.setAttribute(Qt.WA_TranslucentBackground, True)
        self.alert.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.alert.setTextFormat(Qt.PlainText)
        self.alert.setAlignment(Qt.AlignCenter)
        self.alert.setFont(QFont("Segoe UI", 12))
        self.alert.setStyleSheet("QLabel {color:#ffff00;background:transparent;}")
        self.alert_timer = QTimer(self)
        self.alert_timer.setSingleShot(True)
        self.alert_timer.timeout.connect(self.alert.hide)
        self.alert.hide()
        self.tasks = QLabel()
        self.tasks.setTextFormat(Qt.PlainText)
        self.tasks.setWordWrap(True)
        self.tasks.setAlignment(Qt.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.tasks)
        layout.addWidget(scroll)
        self.auto = QCheckBox("Auto show in campaign")
        self.auto.setChecked(bool(owner.s.get("speedrun_auto", False)))
        self.auto.toggled.connect(self.save_auto)
        layout.addWidget(self.auto)
        self.sync = QLabel("Qutm campaign data | checking hourly")
        self.sync.setWordWrap(True)
        layout.addWidget(self.sync)
        refresh = QPushButton("Refresh guide data")
        refresh.clicked.connect(self.fetch)
        layout.addWidget(refresh)
        reset = QPushButton("Reset campaign history")
        reset.clicked.connect(self.reset)
        layout.addWidget(reset)
        self.updated.connect(self.accept)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)
        self.hourly = QTimer(self)
        self.hourly.timeout.connect(self.fetch)
        self.hourly.start(3600000)
        QTimer.singleShot(0, self.fetch)
    def alert_settings(self):
        if getattr(self, "_alert_dialog", None):
            self._alert_dialog.raise_()
            return
        dlg = QDialog(self.owner)
        dlg.setWindowTitle("Speedrun Alerts")
        form = QFormLayout(dlg)
        fields = {}
        for key, label, default in (("town_warn", "Town warning (seconds)", 60),
                                    ("town_late", "Town urgent (seconds)", 120),
                                    ("zone_warn", "Zone reminder (seconds)", 300)):
            spin = QSpinBox(); spin.setRange(15, 3600)
            spin.setValue(int(self.owner.s.get(key, default)))
            form.addRow(label, spin); fields[key] = spin
        preview = AlertPreview(self.owner)
        preview.setWindowModality(Qt.NonModal)
        preview.move(self.alert_position(preview))
        test = QPushButton("Test / Move Alert")
        test.setAutoDefault(False)
        def show_preview():
            preview.show()
            preview.raise_()
        test.clicked.connect(show_preview)
        form.addRow(test)
        form.addRow(QLabel("Drag the yellow test text, then press OK to save."))
        reset_position = QPushButton("Reset Alert Position")
        reset_position.setAutoDefault(False)
        reset_position.clicked.connect(lambda: preview.move(self.alert_position(preview, True)))
        form.addRow(reset_position)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        # Modeless preview must remain interactive while the settings dialog is open.
        dlg.setWindowModality(Qt.NonModal)
        def finish(result):
            if result == QDialog.Accepted:
                center = preview.geometry().center()
                self.owner.s["speed_alert_position"] = [center.x(), center.y()]
                self.owner.s.update({key: spin.value() for key, spin in fields.items()})
                self.owner.s["town_late"] = max(self.owner.s["town_warn"], self.owner.s["town_late"])
                self.warned.clear(); self.owner.save()
            preview.close(); preview.deleteLater(); dlg.deleteLater()
            self._alert_dialog = None
        self._alert_dialog = dlg
        dlg.finished.connect(finish)
        dlg.show()
    def game_focused(self):
        if sys.platform != "win32": return False
        import ctypes
        from ctypes import wintypes
        user = ctypes.windll.user32
        user.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user.GetForegroundWindow()
        title = ctypes.create_unicode_buffer(512)
        user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.GetWindowTextW(hwnd, title, 512)
        return title.value.lower().startswith("path of exile 2")
    def alert_position(self, widget, reset=False):
        from PySide6.QtGui import QCursor
        saved = None if reset else self.owner.s.get("speed_alert_position")
        if isinstance(saved, list) and len(saved) == 2:
            center = QPoint(int(saved[0]), int(saved[1]))
            if QApplication.screenAt(center):
                return QPoint(center.x() - widget.width() // 2, center.y() - widget.height() // 2)
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        bounds = screen.geometry()
        return QPoint(bounds.center().x() - widget.width() // 2, bounds.top() + 24)
    def show_alert(self, message):
        if not self.owner.s.get("speed_alerts", False) or not self.game_focused(): return False
        from PySide6.QtGui import QCursor
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if not screen: return False
        bounds = screen.geometry()
        self.alert.setText(message)
        self.alert.adjustSize()
        self.alert.move(self.alert_position(self.alert))
        self.alert.show()
        self.alert.raise_()
        self.alert_timer.start(6000)
        return True
    def tick_alert(self, area):
        if not self.game_focused(): self.alert.hide()
        now = time.monotonic()
        delta = min(2, max(0, now - self.last_tick))
        self.last_tick = now
        if area and area != self.alert_area:
            self.alert_area = area
            if getattr(self, "shown_tip_zone", None) != area: self.shown_tip_zone = None
            self.area_seconds = 0
            self.warned.clear()
            delta = 0
        if not self.alert_area or not self.owner.guide.log:
            self.alert.hide(); return
        town = self.alert_area.lower().endswith("_town")
        self.area_seconds += delta
        if town: self.town_total += delta
        if not self.owner.s.get("speed_alerts", False):
            self.alert.hide(); return
        elapsed = int(self.area_seconds)
        total = int(self.town_total)
        message = ("Town" if town else "Zone") + f" {elapsed//60}:{elapsed%60:02d} | Town total {total//60}:{total%60:02d}"
        warning = ""
        if town and elapsed >= self.owner.s.get("town_late", 120):
            warning = "Town time high: finish required rewards and gear, then leave."
            level = "urgent"
        elif town and elapsed >= self.owner.s.get("town_warn", 60):
            warning = "Town reminder: batch vendor and quest tasks."
            level = "town"
        elif not town and elapsed >= self.owner.s.get("zone_warn", 300):
            warning = "Zone reminder: check route, required rewards and exit."
            level = "zone"
        if warning:
            if level not in self.warned and self.show_alert(warning):
                self.warned.add(level)
    def save_auto(self, enabled):
        self.owner.s["speedrun_auto"] = bool(enabled)
        self.owner.save()
    def fit_content(self):
        screen = self.screen() or QApplication.primaryScreen()
        if not screen: return
        limit = screen.availableGeometry()
        width = min(440, limit.width())
        self.tasks.setFixedWidth(max(200, width - 48))
        height = self.tasks.heightForWidth(self.tasks.width())
        self.resize(width, min(max(220, height + 180), int(limit.height() * 0.8)))
    def reset(self):
        self.visited.clear()
        self.area_seconds = self.town_total = 0
        self.warned.clear()
        self.previous = ""
        self.render()
    def toggle(self):
        if not self.owner.feature('speedrun'): return
        if self.isVisible(): self.hide()
        else: self.poll(); self.fit_content(); self.show(); self.raise_()
    def poll(self):
        area = self.watcher.poll(self.owner.guide.log)
        key = None
        if area:
            keys = {key.lower(): key for key in self.data}
            key = keys.get(area.lower())
            if not key:
                names = {"clearfell encampment":"G1_town", "the ardura caravan":"G2_town",
                         "ardura caravan":"G2_town", "ziggurat encampment":"G3_town",
                         "kingsmarch":"G4_town", "the grim tangle":"G1_6",
                         "cemetery of the eternals":"G1_7", "the halani gates":"G2_3",
                         "jiquani's sanctum":"G3_6_2", "apex of filth":"G3_11"}
                key = names.get(area.lower())
            if key and key != self.zone:
                self.previous, self.zone = self.zone, key
                self.visited.add(key)
                self.render()
                if self.auto.isChecked() and self.owner.feature('speedrun'): self.show()
            elif not key and re.match(r"^[a-z]\d+_", area, re.I):
                self.zone = ""
                self.render()
        self.tick_alert(key or ("unknown" if area else None))
        if key and key != getattr(self, "last_tip_zone", None):
            self.last_tip_zone = key
            self.render()
        if self.alert_area == "unknown": self.alert.hide(); self.alert_area = ""
        if not self.owner.guide.log:
            self.status.setText("Waiting for POE2 Client.txt")
    def render(self):
        self.status.setText(self.zone or "Waiting for supported campaign area")
        groups = self.data.get(self.zone, {}).get("guide", [])
        lines = []
        for group in groups:
            if group.get("prev") and group["prev"] != self.previous: continue
            if not set(group.get("preq", [])).issubset(self.visited): continue
            for task in group["tasks"]:
                conditions = str(task.get("condition", "")).split(", ")
                met = all(c in self.visited for c in conditions)
                if task.get("show") and not met: continue
                if task.get("hide") and met: continue
                body = plain(task["text"]).strip()
                if body:
                    reward = plain(task.get("reward", "")).strip()
                    lines.append("• " + body + ("\n    Reward: " + reward if reward else ""))
            break
        tips = {
            "G1_6": "Softcore: after Una starts singing, checkpoint respawn may skip the animation.",
            "G1_7": "Softcore: after opening the memorial gate, checkpoint respawn may shorten Lachlann’s dialogue.",
            "G2_3": "Softcore: if Asala is behind at the second gate, respawn at its activated checkpoint.",
            "G3_6_2": "Softcore: checkpoint shortcut only after placing the core. Never respawn while carrying a core.",
            "G2_2": "Follow the paper seals to Balbala.",
            "G2_9_1": "If you have Pounce, use it to cross the towers.",
            "G3_12": "During the scripted wait, consider portaling to town for required tasks.",
            "G3_11": "After taking the idol, consider checkpoint to waypoint and Sunken City entrance to Ziggurat instead of a portal."
        }
        if self.zone in tips and self.zone != getattr(self, "shown_tip_zone", None):
            if self.show_alert(tips[self.zone]): self.shown_tip_zone = self.zone
        self.tasks.setText("\n\n".join(lines) or "No matching campaign tasks")
        self.fit_content()
    def fetch(self):
        if self.busy: return
        self.busy = True
        def worker():
            try:
                request = urllib.request.Request(URL, headers={"User-Agent":"Yogiz-POE2"})
                with urllib.request.urlopen(request, timeout=20) as response:
                    raw = response.read(4000001)
                if len(raw) > 4000000: raise ValueError("Guide too large")
                data = validate(json.loads(raw))
                self.updated.emit(data, "Upstream checked successfully")
            except Exception as exc:
                self.updated.emit(None, "Offline / update failed; keeping cached guide")
        threading.Thread(target=worker, daemon=True).start()
    def accept(self, data, message):
        self.busy = False
        self.sync.setText(message)
        if data is not None and data != self.data:
            try:
                temp = ROOT / "speedrun_cache.tmp"
                temp.write_text(json.dumps(data), encoding="utf-8")
                temp.replace(ROOT / "speedrun_cache.json")
            except OSError: pass
            self.data = data
            self.render()
