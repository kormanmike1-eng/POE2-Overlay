"""Yogiz adaptation of Qutm campaign data (Apache 2.0; see SPEEDRUN_LICENSE.txt)."""
import json
import re
import threading
import urllib.request
from pathlib import Path
from html import unescape
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QScrollArea, QCheckBox, QApplication
from act_decoder_core import AreaLogWatcher, logged_area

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
        layout = QVBoxLayout(self)
        layout.addWidget(titlebar(self, "Campaign Speedrun"))
        self.status = QLabel("Waiting for campaign area")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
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
        self.previous = ""
        self.render()
    def toggle(self):
        if self.isVisible(): self.hide()
        else: self.poll(); self.fit_content(); self.show(); self.raise_()
    def poll(self):
        area = self.watcher.poll(self.owner.guide.log)
        if area:
            keys = {key.lower(): key for key in self.data}
            key = keys.get(area.lower())
            if key and key != self.zone:
                self.previous, self.zone = self.zone, key
                self.visited.add(key)
                self.render()
                if self.auto.isChecked(): self.show()
            elif not key and re.match(r"^[a-z]\d+_", area, re.I):
                self.zone = ""
                self.render()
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
