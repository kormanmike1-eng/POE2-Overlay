"""Automatic PoE2 campaign layout overlay using Exile-UI's MIT-licensed layout artwork.

Copyright (c) 2022 Lailloken for the Exile-UI layout source.
See ACT_DECODER_LICENSE.md. This is an independent PySide6 adaptation.
"""
import json
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QTransform
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QCheckBox, QVBoxLayout, QHBoxLayout,
    QGridLayout, QScrollArea, QFrame,
)

from act_decoder_core import AreaLogWatcher, choices, resolve_area

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "act_decoder_manifest.json"
ASSETS = ROOT / "act_decoder_assets"


class ActDecoder(QWidget):
    """Follow the current zone from Client.txt and show matching layout clues.

    The log identifies the AREA, not the randomized layout. Players choose which
    minimap clue matches, as in the upstream Act-Decoder.
    """

    def __init__(self, owner):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.owner = owner
        self.setWindowTitle("Yogiz POE2 Overlay | Act Decoder")
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setProperty("opaqueInteractive", True)
        self.setMinimumSize(530, 380)
        self.resize(730, 650)
        self.setStyleSheet(
            "QWidget{background:#202020;color:white}"
            "QLabel{background:transparent;color:#eee}"
            "QPushButton{background:#363636;color:white;border:1px solid #555;"
            "padding:7px;border-radius:3px}"
            "QPushButton:hover{background:#4b4b4b}"
            "QScrollArea{border:1px solid #444}"
            "QFrame#previewCard{background:#292929;border:1px solid #555}"
            "QCheckBox{color:#ddd}"
        )
        self.manifest = {}
        try:
            self.manifest = json.loads(MANIFEST.read_text(encoding="utf-8")).get("zones", {})
        except (OSError, ValueError, AttributeError):
            pass
        self.watcher = AreaLogWatcher()
        self.enabled = True
        self.area = None
        self.selected = ()
        self.angle = 0
        self.mirrored = False

        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        self.title = QLabel("Waiting for POE2 campaign zone...")
        self.title.setWordWrap(True)
        toolbar.addWidget(self.title, 1)
        self.auto = QCheckBox("Auto show")
        self.auto.setChecked(bool(owner.s.get("act_decoder_auto", True)))
        self.auto.toggled.connect(self.save_auto)
        toolbar.addWidget(self.auto)
        log_button = QPushButton("Select Client.txt")
        log_button.clicked.connect(self.select_log)
        toolbar.addWidget(log_button)
        self.log_status = QLabel("Detecting game log...")
        self.log_status.setWordWrap(True)
        layout.addWidget(self.log_status)

        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.back = QPushButton("Back")
        self.back.clicked.connect(self.go_back)
        controls.addWidget(self.back)
        rotate = QPushButton("Rotate 90°")
        rotate.clicked.connect(self.rotate)
        controls.addWidget(rotate)
        mirror = QPushButton("Mirror")
        mirror.clicked.connect(self.mirror)
        controls.addWidget(mirror)
        reset = QPushButton("Reset view")
        reset.clicked.connect(self.reset_view)
        controls.addWidget(reset)

        self.notice = QLabel("Enter a campaign zone to see available layouts.")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 1)
        credit = QLabel("Layout images: Lailloken / Exile-UI (MIT). "
                        "Zone detection is automatic; matching random layouts requires minimap clues.")
        credit.setWordWrap(True)
        layout.addWidget(credit)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1200)
        QTimer.singleShot(1500, self.poll)
        self.render()

    def save_auto(self, value):
        self.owner.s["act_decoder_auto"] = bool(value)
        self.owner.save()

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if not self.enabled:
            self.hide()

    def select_log(self):
        self.owner.guide.pick()
        self.watcher = AreaLogWatcher()
        self.poll()

    def poll(self):
        if not self.enabled:
            return
        logfile = self.owner.guide.log
        if not logfile or not Path(logfile).is_file():
            self.log_status.setText("Client.txt not found. Select the POE2 game log.")
            return
        area = self.watcher.poll(logfile)
        if area is not None:
            self.last_logged_area = area
        self.log_status.setText("Log: " + str(logfile) + "\nDetected area: " +
                                getattr(self, "last_logged_area", "No area entry found yet"))
        if area is None:
            return
        current = resolve_area(area, self.manifest)
        if current == self.area:
            return
        self.area = current
        self.selected = ()
        self.angle = 0
        self.mirrored = False
        self.render()
        if current and self.auto.isChecked():
            self.show()
        elif not current:
            self.hide()

    def toggle(self):
        if not self.enabled:
            return
        self.hide() if self.isVisible() else self.show()

    def go_back(self):
        if self.selected:
            self.selected = self.selected[:-1]
            self.render()

    def rotate(self):
        self.angle = (self.angle + 90) % 360
        self.render()

    def mirror(self):
        self.mirrored = not self.mirrored
        self.render()

    def reset_view(self):
        self.angle = 0
        self.mirrored = False
        self.render()

    def pick(self, part):
        self.selected += (part,)
        self.render()

    def image(self, filename, width=310, height=270):
        label = QLabel()
        label.setAlignment(Qt.AlignCenter)
        image_path = ASSETS / filename
        if not image_path.is_file():
            label.setText("Layout image missing from installation")
            label.setMinimumHeight(110)
            return label
        image = QPixmap(str(image_path))
        if image.isNull():
            label.setText("Cannot load layout image")
            label.setMinimumHeight(110)
            return label
        transform = QTransform()
        if self.mirrored:
            transform.scale(-1, 1)
        transform.rotate(self.angle)
        image = image.transformed(transform, Qt.SmoothTransformation)
        label.setPixmap(image.scaled(width, height, Qt.KeepAspectRatio,
                                    Qt.SmoothTransformation))
        return label

    def render(self):
        content = QWidget()
        grid = QGridLayout(content)
        grid.setAlignment(Qt.AlignTop)
        previous = self.scroll.takeWidget()
        self.scroll.setWidget(content)
        if previous:
            previous.deleteLater()
        self.back.setEnabled(bool(self.selected))
        if not self.manifest:
            self.title.setText("Act Decoder unavailable")
            self.notice.setText("The installed layout manifest is missing.")
            return
        if not self.area:
            self.title.setText("Waiting for a supported POE2 campaign zone")
            self.notice.setText("The game log is detected automatically. "
                                "Open a campaign area to show its layouts.")
            return

        info = self.manifest[self.area]
        files = info["files"]
        self.title.setText("Act Decoder  |  " + info["name"].title())
        if not ASSETS.is_dir():
            self.notice.setText("Layout artwork was not bundled into this build. "
                                "Install a complete release to use Act Decoder.")
            return
        variants = choices(files, self.area, self.selected)
        self.notice.setText(
            "Compare the displayed images with your minimap and select the matching clue. "
            "Rotate or mirror the images if needed. "
            + ("Choose a matching clue:" if variants else "Full layout / final clue.")
        )

        offset = 0
        if self.selected:
            chosen = self.area + " " + "_".join(self.selected) + ".jpg"
            if chosen in files:
                card = QFrame()
                card.setObjectName("previewCard")
                box = QVBoxLayout(card)
                box.addWidget(QLabel("Selected: " + " / ".join(self.selected)))
                box.addWidget(self.image(chosen, 630, 420))
                grid.addWidget(card, 0, 0, 1, 2)
                offset = 1

        for index, (part, filename) in enumerate(variants):
            card = QFrame()
            card.setObjectName("previewCard")
            box = QVBoxLayout(card)
            box.addWidget(QLabel("Clue " + part + (" (sample)" if part.startswith("x") else "")))
            if filename:
                box.addWidget(self.image(filename))
            else:
                placeholder = QLabel("More layout clues")
                placeholder.setAlignment(Qt.AlignCenter)
                placeholder.setMinimumHeight(110)
                box.addWidget(placeholder)
            button = QPushButton("Select clue " + part)
            button.clicked.connect(lambda checked=False, value=part: self.pick(value))
            box.addWidget(button)
            grid.addWidget(card, offset + index // 2, index % 2)
        if not variants and not self.selected:
            self.notice.setText("No layout images are indexed for this area.")

    def shutdown(self):
        self.timer.stop()
        self.close()
