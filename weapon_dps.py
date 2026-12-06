"""Raw weapon tooltip DPS, without character or skill calculations."""
import re
from decimal import Decimal

KEYS = [f'{mod}+{key}' for mod in ('Ctrl', 'Ctrl+Shift')
        for key in list('ABEFGHIJKLMNOPQRSTUWYZ') + [f'F{i}' for i in range(1, 13)]]
TYPES = ('Physical', 'Fire', 'Cold', 'Lightning', 'Chaos', 'Unspecified elemental')
NUM = r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
RANGE = re.compile(rf'({NUM})\s*[-–]\s*({NUM})(.*)', re.I)
TAGS = re.compile(r'\s*\(([^()]*)\)')
ELEMENTS = {'fire', 'cold', 'lightning'}

def number(s):
    return Decimal(s.replace(',', ''))

def parse_weapon(raw, exclude_runes=False):
    if not isinstance(raw, str) or len(raw) > 50000:
        raise ValueError('Copy a single weapon from POE2.')
    blocks = re.split(r'(?m)^[ \t]*-{4,}[ \t]*$', raw.replace('\r', '').strip())
    header = blocks[0].splitlines()
    if len(header) < 3 or not header[0].startswith('Item Class: ') or not header[1].startswith('Rarity: '):
        raise ValueError('No English POE2 weapon text found. Hover a weapon and try again.')
    if header[1].split(':', 1)[1].strip() not in ('Normal', 'Magic', 'Rare', 'Unique'):
        raise ValueError('Select an attack weapon.')
    # Only read the printed weapon properties, never add affixes a second time.
    properties = blocks[1].splitlines() if len(blocks) > 1 else []
    ranges = {}
    aps = crit = reload = None
    for line in properties:
        label, sep, value = line.partition(':')
        if not sep: continue
        label, value = label.strip(), value.strip()
        if label in ('Attacks per Second', 'Critical Hit Chance', 'Reload Time'):
            m = re.fullmatch(rf'({NUM})\s*%?(?:\s*\([^()]*\))*', value)
            if not m: raise ValueError('Could not read ' + label + '.')
            n = number(m[1])
            if label == 'Attacks per Second': aps = n
            elif label == 'Critical Hit Chance': crit = n
            else: reload = n
        elif label in ('Physical Damage', 'Elemental Damage', 'Fire Damage', 'Cold Damage', 'Lightning Damage', 'Chaos Damage'):
            # Thousands separators have no following whitespace. Elemental
            # components are separated by a comma followed by whitespace.
            for component in re.split(r',\s+', value):
                m = RANGE.fullmatch(component.strip())
                if not m: raise ValueError('Could not read ' + label + '.')
                low, high = number(m[1]), number(m[2])
                tags = [t.casefold().strip() for t in TAGS.findall(m[3])]
                if TAGS.sub('', m[3]).strip() or high < low:
                    raise ValueError('Unrecognized damage range.')
                kinds = [t for t in tags if t in ELEMENTS]
                if label == 'Elemental Damage':
                    if len(kinds) > 1: raise ValueError('Ambiguous elemental damage.')
                    kind = kinds[0].title() if kinds else 'Unspecified elemental'
                else:
                    kind = label.removesuffix(' Damage')
                    if kinds and kinds != [kind.casefold()]:
                        raise ValueError('Conflicting damage type.')
                if kind in ranges:
                    raise ValueError('Duplicate damage type; cannot calculate reliably.')
                ranges[kind] = (low, high)
    if aps is None or aps <= 0 or not ranges:
        raise ValueError('This item has no readable attack damage and attack speed. Spell DPS is not supported.')
    if 'Unspecified elemental' in ranges and any(t in ranges for t in ('Fire', 'Cold', 'Lightning')):
        raise ValueError('Ambiguous elemental damage totals.')
    if exclude_runes:
        ranges, aps = without_runes(blocks, ranges, aps)
    dps = {kind: (lo + hi) * aps / 2 for kind, (lo, hi) in ranges.items()}
    elemental = sum((dps.get(k, Decimal(0)) for k in ('Fire', 'Cold', 'Lightning', 'Unspecified elemental')), Decimal(0))
    return {'name': ' / '.join(header[2:]), 'class': header[0].split(':', 1)[1].strip(),
            'aps': aps, 'crit': crit, 'reload': reload, 'ranges': ranges, 'dps': dps,
            'elemental': elemental, 'total': sum(dps.values(), Decimal(0))}

def without_runes(blocks, ranges, aps):
    """Estimate weapon properties without supported local rune bonuses."""
    pattern = re.compile(r'(\d+(?:\.\d+)?)(?:\([^)]*\))?% increased (Physical Damage|Attack Speed)', re.I)
    totals = {'physical damage': Decimal(0), 'attack speed': Decimal(0)}
    runes = dict(totals)
    lines = [line.strip() for block in blocks[2:] for line in block.splitlines()]
    if not any(line.lower().endswith('(rune)') for line in lines):
        return ranges, aps
    for line in lines:
        is_rune = line.lower().endswith('(rune)')
        clean = re.sub(r'\s*\(rune\)$', '', line, flags=re.I)
        match = pattern.fullmatch(clean)
        if match:
            key = match[2].lower()
            totals[key] += number(match[1])
            if is_rune:
                runes[key] += number(match[1])
        elif is_rune:
            raise ValueError('Rune exclusion unavailable for this rune modifier.')
        elif not line.startswith('{') and re.search(r'%.*(?:physical damage|attack speed)', line, re.I):
            raise ValueError('Rune exclusion unavailable for ambiguous percentage modifiers.')
    def factor(key):
        return (100 + totals[key] - runes[key]) / (100 + totals[key])
    adjusted = dict(ranges)
    if runes['physical damage'] and 'Physical' in adjusted:
        adjusted['Physical'] = tuple((v * factor('physical damage')).quantize(Decimal('0.01')) for v in adjusted['Physical'])
    if runes['attack speed']:
        aps = (aps * factor('attack speed')).quantize(Decimal('0.0001'))
    return adjusted, aps


def create_checker(owner, title_bar):
    import sys
    import time
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QComboBox, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
        QApplication, QDialog, QDialogButtonBox, QPlainTextEdit, QSizeGrip, QCheckBox)
    from chat_macros import _send, _tap

    class Checker(QWidget):
        def __init__(self):
            super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setWindowTitle('Yogiz POE2 Overlay | Weapon DPS Checker')
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAutoFillBackground(False)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setStyleSheet('QWidget{background:transparent;color:white;} QLabel{background:transparent;color:white;} QPushButton,QComboBox{background:#383838;color:white;border:1px solid #666;padding:5px;} QComboBox QAbstractItemView{background:#202020;color:white;selection-background-color:#555;} QTableWidget{background:transparent;alternate-background-color:transparent;color:white;border:0;gridline-color:rgba(180,180,180,90);} QTableWidget::item{background:transparent;color:white;} QTableWidget::item:selected{background:rgba(70,90,120,180);} QHeaderView{background:transparent;} QHeaderView::section{background:transparent;color:white;padding:5px;border:0;} QTableCornerButton::section{background:transparent;border:0;} QScrollBar{background:transparent;} QScrollBar::handle{background:#666;border-radius:3px;}')
            self.resize(440, 420)
            self.setMinimumSize(350, 320)
            self.key = owner.s.get('dps_hotkey', owner.s.get('upgrade_hotkey', 'Ctrl+F'))
            if self.key not in KEYS: self.key = 'Ctrl+F'
            self.phase = None
            self.down = False
            self.deadline = 0
            self.sequence = 0
            self.game = 0
            self.user = None
            if sys.platform == 'win32':
                self.user = ctypes.WinDLL('user32', use_last_error=True)
                self.user.GetForegroundWindow.restype = wintypes.HWND
                self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
                self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
                self.user.GetAsyncKeyState.restype = ctypes.c_short
                self.user.GetClipboardSequenceNumber.restype = wintypes.DWORD
            layout = QVBoxLayout(self)
            layout.addWidget(title_bar(self, 'Yogiz POE2 Overlay | Weapon DPS Checker'))
            row = QHBoxLayout()
            self.bind = QComboBox(); self.bind.addItems(KEYS); self.bind.setCurrentText(self.key)
            row.addWidget(QLabel('Keybind')); row.addWidget(self.bind, 1)
            paste = QPushButton('Paste weapon'); paste.clicked.connect(self.paste); row.addWidget(paste)
            layout.addLayout(row)
            self.last_raw = None
            self.exclude_runes = QCheckBox('Exclude Runes (estimated DPS)')
            self.exclude_runes.setChecked(owner.s.get('dps_exclude_runes', False) is True)
            layout.addWidget(self.exclude_runes)
            self.exclude_runes.toggled.connect(self.rune_changed)
            self.status = QLabel('Hover a weapon in POE2 and press ' + self.key + '.'); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText); layout.addWidget(self.status)
            self.names = QLabel(); self.names.setWordWrap(True); self.names.setTextFormat(Qt.PlainText); layout.addWidget(self.names)
            self.total = QLabel('Total weapon DPS: --'); self.total.setStyleSheet('font-size:22px;font-weight:bold;color:#83d6a0;'); layout.addWidget(self.total)
            self.table = QTableWidget(0, 3)
            self.table.setHorizontalHeaderLabels(['Damage type', 'Damage range', 'DPS'])
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.table.verticalHeader().hide()
            self.table.setAutoFillBackground(False)
            self.table.viewport().setAutoFillBackground(False)
            self.table.horizontalHeader().viewport().setAutoFillBackground(False)
            self.table.setAlternatingRowColors(False)
            layout.addWidget(self.table, 1)
            self.details = QLabel(); self.details.setWordWrap(True); self.details.setTextFormat(Qt.PlainText); layout.addWidget(self.details)
            note = QLabel('Raw weapon DPS = average damage × attacks per second. Excludes skill modifiers, critical strikes, reload downtime and character bonuses.')
            note.setWordWrap(True); layout.addWidget(note)
            row = QHBoxLayout()
            row.addStretch()
            grip = QSizeGrip(self); grip.setFixedSize(24, 24)
            grip.setStyleSheet('QSizeGrip{background:#555;border:1px solid #aaa;}')
            grip.setToolTip('Drag to resize window')
            row.addWidget(grip); layout.addLayout(row)
            self.bind.currentTextChanged.connect(self.key_changed)
            self.timer = QTimer(self); self.timer.setInterval(25); self.timer.timeout.connect(self.poll)
            self.position_timer = QTimer(self)
            self.position_timer.setSingleShot(True)
            self.position_timer.setInterval(300)
            self.position_timer.timeout.connect(self.save_position)
            size = owner.s.get('dps_size')
            if isinstance(size, (list, tuple)) and len(size) == 2 and all(type(v) is int and 0 < v < 10000 for v in size):
                self.resize(*size)
            saved = owner.s.get('dps_position')
            if isinstance(saved, (list, tuple)) and len(saved) == 2 and all(type(v) is int for v in saved):
                point = QPoint(*saved)
                if any(screen.availableGeometry().contains(point) for screen in QApplication.screens()):
                    self.move(point)
            self._position_ready = True
        def set_enabled(self, enabled):
            if enabled:
                if not self.timer.isActive(): self.down = True; self.timer.start()
            else:
                self.timer.stop(); self.phase = None; self.down = False; self.hide()
        def open(self):
            if not owner.feature('dps'): return
            self.show(); self.raise_(); self.activateWindow()
            QTimer.singleShot(0, self.fit_content)
        def key_changed(self, key):
            self.key = key; self.phase = None; self.down = True
            owner.s['dps_hotkey'] = key; owner.save()
            self.status.setText('Shortcut saved: ' + key + '. Choose another if it conflicts with the game or Price Checker.')
        def paste(self):
            dlg = QDialog(self); dlg.setProperty('opaqueInteractive', True)
            dlg.setAttribute(Qt.WA_TranslucentBackground, False); dlg.setAutoFillBackground(True)
            dlg.setStyleSheet('QDialog{background:#202020;color:white;} QLabel{background:transparent;color:white;} QPlainTextEdit{background:#303030;color:white;border:1px solid #666;} QPushButton{background:#383838;color:white;border:1px solid #666;padding:5px;}')
            dlg.setWindowTitle('Yogiz POE2 Overlay | Paste weapon'); dlg.resize(520, 360)
            layout = QVBoxLayout(dlg); layout.addWidget(QLabel('Copy a weapon in POE2 with Ctrl+C, then paste its text below.'))
            edit = QPlainTextEdit(); layout.addWidget(edit)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); layout.addWidget(buttons)
            if dlg.exec(): self.accept_item(edit.toPlainText())
        def clear_result(self):
            self.last_raw = None
            self.names.clear(); self.total.setText('Total weapon DPS: --'); self.table.setRowCount(0); self.details.clear()
        def show_result(self):
            self.show(); self.raise_()
            QTimer.singleShot(0, self.fit_content)
        def moveEvent(self, event):
            super().moveEvent(event)
            if getattr(self, '_position_ready', False):
                self.position_timer.start()
        def resizeEvent(self, event):
            super().resizeEvent(event)
            if getattr(self, '_position_ready', False):
                self.position_timer.start()
        def fit_content(self):
            self.table.resizeRowsToContents()
            height = self.table.horizontalHeader().height() + sum(self.table.rowHeight(i) for i in range(self.table.rowCount())) + 8
            self.layout().activate()
            target = max(self.minimumHeight(), self.minimumSizeHint().height(), self.height() - self.table.height() + height)
            screen = self.screen()
            if screen:
                target = min(target, max(self.minimumHeight(), screen.availableGeometry().bottom() - self.y() + 1))
            self.resize(self.width(), target)
        def save_position(self):
            p = self.pos()
            owner.s['dps_position'] = [p.x(), p.y()]
            owner.s['dps_size'] = [self.width(), self.height()]
            owner.save()
        def rune_changed(self, checked):
            owner.s['dps_exclude_runes'] = checked
            owner.save()
            if self.last_raw is not None:
                self.accept_item(self.last_raw)

        def accept_item(self, raw):
            self.clear_result()
            self.last_raw = raw
            try:
                item = parse_weapon(raw, exclude_runes=self.exclude_runes.isChecked())
                self.names.setText(item['name'])
                self.total.setText(f"Total weapon DPS: {item['total']:,.1f}" + (" (estimated, no runes)" if self.exclude_runes.isChecked() else ""))
                rows = []
                for kind in TYPES:
                    if kind in item['ranges']:
                        lo, hi = item['ranges'][kind]
                        rows.append((kind, f'{lo:,f} - {hi:,f}', f"{item['dps'][kind]:,.1f}"))
                if item['elemental']:
                    rows.append(('Elemental total', '', f"{item['elemental']:,.1f}"))
                self.table.setRowCount(len(rows))
                for i, row in enumerate(rows):
                    for j, value in enumerate(row): self.table.setItem(i, j, QTableWidgetItem(value))
                details = f"Attacks/sec: {item['aps']:f}"
                if item['crit'] is not None: details += f" | Crit: {item['crit']:f}%"
                if item['reload'] is not None: details += f" | Reload: {item['reload']:f}s (not included)"
                self.details.setText(details)
                self.status.setText('Hover another weapon and press ' + self.key + '.')
            except ValueError as exc:
                self.status.setText(str(exc))
            self.show_result()
        def foreground_game(self):
            hwnd = self.user.GetForegroundWindow()
            title = ctypes.create_unicode_buffer(256)
            self.user.GetWindowTextW(hwnd, title, len(title))
            return hwnd if title.value.strip().casefold() == 'path of exile 2' else 0
        def pressed(self, vk):
            return bool(self.user.GetAsyncKeyState(vk) & 0x8000)
        def poll(self):
            if not self.user: return
            now = time.monotonic()
            bits = self.key.split('+'); key = bits[-1]
            vk = 0x6f + int(key[1:]) if key.startswith('F') and len(key)>1 else ord(key)
            mods = {'Ctrl': 0x11, 'Shift': 0x10, 'Alt': 0x12}
            down = self.pressed(vk) and all(self.pressed(v) == (m in bits[:-1]) for m,v in mods.items())
            rising = down and not self.down; self.down = down
            hwnd = self.foreground_game()
            if self.phase and hwnd != self.game:
                self.phase = None
                return
            if self.phase and now > self.deadline:
                self.phase = None
                self.clear_result(); self.status.setText('No weapon text received. Hover a weapon and try again, or use Paste weapon.'); self.show_result()
                return
            if self.phase == 'release':
                if self.pressed(vk) or any(self.pressed(v) for v in mods.values()): return
                self.sequence = self.user.GetClipboardSequenceNumber()
                try:
                    _send(vk=0x11)
                    try: _tap(0x43)
                    finally: _send(vk=0x11, flags=2)
                except OSError as exc:
                    self.phase = None; self.clear_result(); self.status.setText(str(exc)); self.show_result(); return
                self.phase = 'clipboard'; self.deadline = now + 1.5
            elif self.phase == 'clipboard':
                if self.user.GetClipboardSequenceNumber() != self.sequence:
                    self.phase = None
                    self.accept_item(QApplication.clipboard().text())
            elif rising and hwnd:
                self.game = hwnd; self.phase = 'release'; self.deadline = now + 2.5
        def shutdown(self):
            if self.position_timer.isActive():
                self.position_timer.stop(); self.save_position()
            self.timer.stop(); self.phase = None; self.hide()

    return Checker()
, re.I)
    totals = {'physical damage': Decimal(0), 'attack speed': Decimal(0)}
    runes = dict(totals)
    for block in blocks[2:]:
        for line in block.splitlines():
            line = line.strip()
            is_rune = line.lower().endswith('(rune)')
            clean = re.sub(r'\s*\(rune\)
    import sys
    import time
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QComboBox, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
        QApplication, QDialog, QDialogButtonBox, QPlainTextEdit, QSizeGrip)
    from chat_macros import _send, _tap

    class Checker(QWidget):
        def __init__(self):
            super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setWindowTitle('Yogiz POE2 Overlay | Weapon DPS Checker')
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAutoFillBackground(False)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setStyleSheet('QWidget{background:transparent;color:white;} QLabel{background:transparent;color:white;} QPushButton,QComboBox{background:#383838;color:white;border:1px solid #666;padding:5px;} QComboBox QAbstractItemView{background:#202020;color:white;selection-background-color:#555;} QTableWidget{background:transparent;alternate-background-color:transparent;color:white;border:0;gridline-color:rgba(180,180,180,90);} QTableWidget::item{background:transparent;color:white;} QTableWidget::item:selected{background:rgba(70,90,120,180);} QHeaderView{background:transparent;} QHeaderView::section{background:transparent;color:white;padding:5px;border:0;} QTableCornerButton::section{background:transparent;border:0;} QScrollBar{background:transparent;} QScrollBar::handle{background:#666;border-radius:3px;}')
            self.resize(440, 420)
            self.setMinimumSize(350, 320)
            self.key = owner.s.get('dps_hotkey', owner.s.get('upgrade_hotkey', 'Ctrl+F'))
            if self.key not in KEYS: self.key = 'Ctrl+F'
            self.phase = None
            self.down = False
            self.deadline = 0
            self.sequence = 0
            self.game = 0
            self.user = None
            if sys.platform == 'win32':
                self.user = ctypes.WinDLL('user32', use_last_error=True)
                self.user.GetForegroundWindow.restype = wintypes.HWND
                self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
                self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
                self.user.GetAsyncKeyState.restype = ctypes.c_short
                self.user.GetClipboardSequenceNumber.restype = wintypes.DWORD
            layout = QVBoxLayout(self)
            layout.addWidget(title_bar(self, 'Yogiz POE2 Overlay | Weapon DPS Checker'))
            row = QHBoxLayout()
            self.bind = QComboBox(); self.bind.addItems(KEYS); self.bind.setCurrentText(self.key)
            row.addWidget(QLabel('Keybind')); row.addWidget(self.bind, 1)
            paste = QPushButton('Paste weapon'); paste.clicked.connect(self.paste); row.addWidget(paste)
            layout.addLayout(row)
            self.status = QLabel('Hover a weapon in POE2 and press ' + self.key + '.'); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText); layout.addWidget(self.status)
            self.names = QLabel(); self.names.setWordWrap(True); self.names.setTextFormat(Qt.PlainText); layout.addWidget(self.names)
            self.total = QLabel('Total weapon DPS: --'); self.total.setStyleSheet('font-size:22px;font-weight:bold;color:#83d6a0;'); layout.addWidget(self.total)
            self.table = QTableWidget(0, 3)
            self.table.setHorizontalHeaderLabels(['Damage type', 'Damage range', 'DPS'])
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.table.verticalHeader().hide()
            self.table.setAutoFillBackground(False)
            self.table.viewport().setAutoFillBackground(False)
            self.table.horizontalHeader().viewport().setAutoFillBackground(False)
            self.table.setAlternatingRowColors(False)
            layout.addWidget(self.table, 1)
            self.details = QLabel(); self.details.setWordWrap(True); self.details.setTextFormat(Qt.PlainText); layout.addWidget(self.details)
            note = QLabel('Raw weapon DPS = average damage × attacks per second. Excludes skill modifiers, critical strikes, reload downtime and character bonuses.')
            note.setWordWrap(True); layout.addWidget(note)
            row = QHBoxLayout()
            row.addStretch()
            grip = QSizeGrip(self); grip.setFixedSize(24, 24)
            grip.setStyleSheet('QSizeGrip{background:#555;border:1px solid #aaa;}')
            grip.setToolTip('Drag to resize window')
            row.addWidget(grip); layout.addLayout(row)
            self.bind.currentTextChanged.connect(self.key_changed)
            self.timer = QTimer(self); self.timer.setInterval(25); self.timer.timeout.connect(self.poll)
            self.position_timer = QTimer(self)
            self.position_timer.setSingleShot(True)
            self.position_timer.setInterval(300)
            self.position_timer.timeout.connect(self.save_position)
            size = owner.s.get('dps_size')
            if isinstance(size, (list, tuple)) and len(size) == 2 and all(type(v) is int and 0 < v < 10000 for v in size):
                self.resize(*size)
            saved = owner.s.get('dps_position')
            if isinstance(saved, (list, tuple)) and len(saved) == 2 and all(type(v) is int for v in saved):
                point = QPoint(*saved)
                if any(screen.availableGeometry().contains(point) for screen in QApplication.screens()):
                    self.move(point)
            self._position_ready = True
        def set_enabled(self, enabled):
            if enabled:
                if not self.timer.isActive(): self.down = True; self.timer.start()
            else:
                self.timer.stop(); self.phase = None; self.down = False; self.hide()
        def open(self):
            if not owner.feature('dps'): return
            self.show(); self.raise_(); self.activateWindow()
            QTimer.singleShot(0, self.fit_content)
        def key_changed(self, key):
            self.key = key; self.phase = None; self.down = True
            owner.s['dps_hotkey'] = key; owner.save()
            self.status.setText('Shortcut saved: ' + key + '. Choose another if it conflicts with the game or Price Checker.')
        def paste(self):
            dlg = QDialog(self); dlg.setProperty('opaqueInteractive', True)
            dlg.setAttribute(Qt.WA_TranslucentBackground, False); dlg.setAutoFillBackground(True)
            dlg.setStyleSheet('QDialog{background:#202020;color:white;} QLabel{background:transparent;color:white;} QPlainTextEdit{background:#303030;color:white;border:1px solid #666;} QPushButton{background:#383838;color:white;border:1px solid #666;padding:5px;}')
            dlg.setWindowTitle('Yogiz POE2 Overlay | Paste weapon'); dlg.resize(520, 360)
            layout = QVBoxLayout(dlg); layout.addWidget(QLabel('Copy a weapon in POE2 with Ctrl+C, then paste its text below.'))
            edit = QPlainTextEdit(); layout.addWidget(edit)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); layout.addWidget(buttons)
            if dlg.exec(): self.accept_item(edit.toPlainText())
        def clear_result(self):
            self.names.clear(); self.total.setText('Total weapon DPS: --'); self.table.setRowCount(0); self.details.clear()
        def show_result(self):
            self.show(); self.raise_()
            QTimer.singleShot(0, self.fit_content)
        def moveEvent(self, event):
            super().moveEvent(event)
            if getattr(self, '_position_ready', False):
                self.position_timer.start()
        def resizeEvent(self, event):
            super().resizeEvent(event)
            if getattr(self, '_position_ready', False):
                self.position_timer.start()
        def fit_content(self):
            self.table.resizeRowsToContents()
            height = self.table.horizontalHeader().height() + sum(self.table.rowHeight(i) for i in range(self.table.rowCount())) + 8
            self.layout().activate()
            target = max(self.minimumHeight(), self.minimumSizeHint().height(), self.height() - self.table.height() + height)
            screen = self.screen()
            if screen:
                target = min(target, max(self.minimumHeight(), screen.availableGeometry().bottom() - self.y() + 1))
            self.resize(self.width(), target)
        def save_position(self):
            p = self.pos()
            owner.s['dps_position'] = [p.x(), p.y()]
            owner.s['dps_size'] = [self.width(), self.height()]
            owner.save()
        def accept_item(self, raw):
            self.clear_result()
            try:
                item = parse_weapon(raw)
                self.names.setText(item['name'])
                self.total.setText(f"Total weapon DPS: {item['total']:,.1f}")
                rows = []
                for kind in TYPES:
                    if kind in item['ranges']:
                        lo, hi = item['ranges'][kind]
                        rows.append((kind, f'{lo:,f} - {hi:,f}', f"{item['dps'][kind]:,.1f}"))
                if item['elemental']:
                    rows.append(('Elemental total', '', f"{item['elemental']:,.1f}"))
                self.table.setRowCount(len(rows))
                for i, row in enumerate(rows):
                    for j, value in enumerate(row): self.table.setItem(i, j, QTableWidgetItem(value))
                details = f"Attacks/sec: {item['aps']:f}"
                if item['crit'] is not None: details += f" | Crit: {item['crit']:f}%"
                if item['reload'] is not None: details += f" | Reload: {item['reload']:f}s (not included)"
                self.details.setText(details)
                self.status.setText('Hover another weapon and press ' + self.key + '.')
            except ValueError as exc:
                self.status.setText(str(exc))
            self.show_result()
        def foreground_game(self):
            hwnd = self.user.GetForegroundWindow()
            title = ctypes.create_unicode_buffer(256)
            self.user.GetWindowTextW(hwnd, title, len(title))
            return hwnd if title.value.strip().casefold() == 'path of exile 2' else 0
        def pressed(self, vk):
            return bool(self.user.GetAsyncKeyState(vk) & 0x8000)
        def poll(self):
            if not self.user: return
            now = time.monotonic()
            bits = self.key.split('+'); key = bits[-1]
            vk = 0x6f + int(key[1:]) if key.startswith('F') and len(key)>1 else ord(key)
            mods = {'Ctrl': 0x11, 'Shift': 0x10, 'Alt': 0x12}
            down = self.pressed(vk) and all(self.pressed(v) == (m in bits[:-1]) for m,v in mods.items())
            rising = down and not self.down; self.down = down
            hwnd = self.foreground_game()
            if self.phase and hwnd != self.game:
                self.phase = None
                return
            if self.phase and now > self.deadline:
                self.phase = None
                self.clear_result(); self.status.setText('No weapon text received. Hover a weapon and try again, or use Paste weapon.'); self.show_result()
                return
            if self.phase == 'release':
                if self.pressed(vk) or any(self.pressed(v) for v in mods.values()): return
                self.sequence = self.user.GetClipboardSequenceNumber()
                try:
                    _send(vk=0x11)
                    try: _tap(0x43)
                    finally: _send(vk=0x11, flags=2)
                except OSError as exc:
                    self.phase = None; self.clear_result(); self.status.setText(str(exc)); self.show_result(); return
                self.phase = 'clipboard'; self.deadline = now + 1.5
            elif self.phase == 'clipboard':
                if self.user.GetClipboardSequenceNumber() != self.sequence:
                    self.phase = None
                    self.accept_item(QApplication.clipboard().text())
            elif rising and hwnd:
                self.game = hwnd; self.phase = 'release'; self.deadline = now + 2.5
        def shutdown(self):
            if self.position_timer.isActive():
                self.position_timer.stop(); self.save_position()
            self.timer.stop(); self.phase = None; self.hide()

    return Checker()
, '', line, flags=re.I)
            match = pattern.fullmatch(clean)
            if match:
                key = match[2].lower()
                totals[key] += number(match[1])
                if is_rune:
                    runes[key] += number(match[1])
            elif is_rune:
                raise ValueError('Rune exclusion unavailable for this rune modifier.')
            elif re.search(r'\(socketed\)|\(soul core\)|\(talisman\)', line, re.I):
                raise ValueError('Rune exclusion unavailable with other socket modifiers.')
            elif re.search(r'%.*(?:physical damage|attack speed)', line, re.I) and not line.startswith('{'):
                if not re.search(r'\(rune\)', line, re.I):
                    raise ValueError('Rune exclusion unavailable for ambiguous percentage modifiers.')
    def factor(key):
        return (100 + totals[key] - runes[key]) / (100 + totals[key])
    adjusted = dict(ranges)
    if runes['physical damage'] and 'Physical' in adjusted:
        adjusted['Physical'] = tuple((v * factor('physical damage')).quantize(Decimal('0.01')) for v in adjusted['Physical'])
    if runes['attack speed']:
        aps = (aps * factor('attack speed')).quantize(Decimal('0.0001'))
    return adjusted, aps


def create_checker(owner, title_bar):
    import sys
    import time
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import Qt, QTimer, QPoint
    from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QComboBox, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
        QApplication, QDialog, QDialogButtonBox, QPlainTextEdit, QSizeGrip)
    from chat_macros import _send, _tap

    class Checker(QWidget):
        def __init__(self):
            super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.setWindowTitle('Yogiz POE2 Overlay | Weapon DPS Checker')
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAutoFillBackground(False)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self.setStyleSheet('QWidget{background:transparent;color:white;} QLabel{background:transparent;color:white;} QPushButton,QComboBox{background:#383838;color:white;border:1px solid #666;padding:5px;} QComboBox QAbstractItemView{background:#202020;color:white;selection-background-color:#555;} QTableWidget{background:transparent;alternate-background-color:transparent;color:white;border:0;gridline-color:rgba(180,180,180,90);} QTableWidget::item{background:transparent;color:white;} QTableWidget::item:selected{background:rgba(70,90,120,180);} QHeaderView{background:transparent;} QHeaderView::section{background:transparent;color:white;padding:5px;border:0;} QTableCornerButton::section{background:transparent;border:0;} QScrollBar{background:transparent;} QScrollBar::handle{background:#666;border-radius:3px;}')
            self.resize(440, 420)
            self.setMinimumSize(350, 320)
            self.key = owner.s.get('dps_hotkey', owner.s.get('upgrade_hotkey', 'Ctrl+F'))
            if self.key not in KEYS: self.key = 'Ctrl+F'
            self.phase = None
            self.down = False
            self.deadline = 0
            self.sequence = 0
            self.game = 0
            self.user = None
            if sys.platform == 'win32':
                self.user = ctypes.WinDLL('user32', use_last_error=True)
                self.user.GetForegroundWindow.restype = wintypes.HWND
                self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
                self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
                self.user.GetAsyncKeyState.restype = ctypes.c_short
                self.user.GetClipboardSequenceNumber.restype = wintypes.DWORD
            layout = QVBoxLayout(self)
            layout.addWidget(title_bar(self, 'Yogiz POE2 Overlay | Weapon DPS Checker'))
            row = QHBoxLayout()
            self.bind = QComboBox(); self.bind.addItems(KEYS); self.bind.setCurrentText(self.key)
            row.addWidget(QLabel('Keybind')); row.addWidget(self.bind, 1)
            paste = QPushButton('Paste weapon'); paste.clicked.connect(self.paste); row.addWidget(paste)
            layout.addLayout(row)
            self.status = QLabel('Hover a weapon in POE2 and press ' + self.key + '.'); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText); layout.addWidget(self.status)
            self.names = QLabel(); self.names.setWordWrap(True); self.names.setTextFormat(Qt.PlainText); layout.addWidget(self.names)
            self.total = QLabel('Total weapon DPS: --'); self.total.setStyleSheet('font-size:22px;font-weight:bold;color:#83d6a0;'); layout.addWidget(self.total)
            self.table = QTableWidget(0, 3)
            self.table.setHorizontalHeaderLabels(['Damage type', 'Damage range', 'DPS'])
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.table.verticalHeader().hide()
            self.table.setAutoFillBackground(False)
            self.table.viewport().setAutoFillBackground(False)
            self.table.horizontalHeader().viewport().setAutoFillBackground(False)
            self.table.setAlternatingRowColors(False)
            layout.addWidget(self.table, 1)
            self.details = QLabel(); self.details.setWordWrap(True); self.details.setTextFormat(Qt.PlainText); layout.addWidget(self.details)
            note = QLabel('Raw weapon DPS = average damage × attacks per second. Excludes skill modifiers, critical strikes, reload downtime and character bonuses.')
            note.setWordWrap(True); layout.addWidget(note)
            row = QHBoxLayout()
            row.addStretch()
            grip = QSizeGrip(self); grip.setFixedSize(24, 24)
            grip.setStyleSheet('QSizeGrip{background:#555;border:1px solid #aaa;}')
            grip.setToolTip('Drag to resize window')
            row.addWidget(grip); layout.addLayout(row)
            self.bind.currentTextChanged.connect(self.key_changed)
            self.timer = QTimer(self); self.timer.setInterval(25); self.timer.timeout.connect(self.poll)
            self.position_timer = QTimer(self)
            self.position_timer.setSingleShot(True)
            self.position_timer.setInterval(300)
            self.position_timer.timeout.connect(self.save_position)
            size = owner.s.get('dps_size')
            if isinstance(size, (list, tuple)) and len(size) == 2 and all(type(v) is int and 0 < v < 10000 for v in size):
                self.resize(*size)
            saved = owner.s.get('dps_position')
            if isinstance(saved, (list, tuple)) and len(saved) == 2 and all(type(v) is int for v in saved):
                point = QPoint(*saved)
                if any(screen.availableGeometry().contains(point) for screen in QApplication.screens()):
                    self.move(point)
            self._position_ready = True
        def set_enabled(self, enabled):
            if enabled:
                if not self.timer.isActive(): self.down = True; self.timer.start()
            else:
                self.timer.stop(); self.phase = None; self.down = False; self.hide()
        def open(self):
            if not owner.feature('dps'): return
            self.show(); self.raise_(); self.activateWindow()
            QTimer.singleShot(0, self.fit_content)
        def key_changed(self, key):
            self.key = key; self.phase = None; self.down = True
            owner.s['dps_hotkey'] = key; owner.save()
            self.status.setText('Shortcut saved: ' + key + '. Choose another if it conflicts with the game or Price Checker.')
        def paste(self):
            dlg = QDialog(self); dlg.setProperty('opaqueInteractive', True)
            dlg.setAttribute(Qt.WA_TranslucentBackground, False); dlg.setAutoFillBackground(True)
            dlg.setStyleSheet('QDialog{background:#202020;color:white;} QLabel{background:transparent;color:white;} QPlainTextEdit{background:#303030;color:white;border:1px solid #666;} QPushButton{background:#383838;color:white;border:1px solid #666;padding:5px;}')
            dlg.setWindowTitle('Yogiz POE2 Overlay | Paste weapon'); dlg.resize(520, 360)
            layout = QVBoxLayout(dlg); layout.addWidget(QLabel('Copy a weapon in POE2 with Ctrl+C, then paste its text below.'))
            edit = QPlainTextEdit(); layout.addWidget(edit)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); layout.addWidget(buttons)
            if dlg.exec(): self.accept_item(edit.toPlainText())
        def clear_result(self):
            self.names.clear(); self.total.setText('Total weapon DPS: --'); self.table.setRowCount(0); self.details.clear()
        def show_result(self):
            self.show(); self.raise_()
            QTimer.singleShot(0, self.fit_content)
        def moveEvent(self, event):
            super().moveEvent(event)
            if getattr(self, '_position_ready', False):
                self.position_timer.start()
        def resizeEvent(self, event):
            super().resizeEvent(event)
            if getattr(self, '_position_ready', False):
                self.position_timer.start()
        def fit_content(self):
            self.table.resizeRowsToContents()
            height = self.table.horizontalHeader().height() + sum(self.table.rowHeight(i) for i in range(self.table.rowCount())) + 8
            self.layout().activate()
            target = max(self.minimumHeight(), self.minimumSizeHint().height(), self.height() - self.table.height() + height)
            screen = self.screen()
            if screen:
                target = min(target, max(self.minimumHeight(), screen.availableGeometry().bottom() - self.y() + 1))
            self.resize(self.width(), target)
        def save_position(self):
            p = self.pos()
            owner.s['dps_position'] = [p.x(), p.y()]
            owner.s['dps_size'] = [self.width(), self.height()]
            owner.save()
        def accept_item(self, raw):
            self.clear_result()
            try:
                item = parse_weapon(raw)
                self.names.setText(item['name'])
                self.total.setText(f"Total weapon DPS: {item['total']:,.1f}")
                rows = []
                for kind in TYPES:
                    if kind in item['ranges']:
                        lo, hi = item['ranges'][kind]
                        rows.append((kind, f'{lo:,f} - {hi:,f}', f"{item['dps'][kind]:,.1f}"))
                if item['elemental']:
                    rows.append(('Elemental total', '', f"{item['elemental']:,.1f}"))
                self.table.setRowCount(len(rows))
                for i, row in enumerate(rows):
                    for j, value in enumerate(row): self.table.setItem(i, j, QTableWidgetItem(value))
                details = f"Attacks/sec: {item['aps']:f}"
                if item['crit'] is not None: details += f" | Crit: {item['crit']:f}%"
                if item['reload'] is not None: details += f" | Reload: {item['reload']:f}s (not included)"
                self.details.setText(details)
                self.status.setText('Hover another weapon and press ' + self.key + '.')
            except ValueError as exc:
                self.status.setText(str(exc))
            self.show_result()
        def foreground_game(self):
            hwnd = self.user.GetForegroundWindow()
            title = ctypes.create_unicode_buffer(256)
            self.user.GetWindowTextW(hwnd, title, len(title))
            return hwnd if title.value.strip().casefold() == 'path of exile 2' else 0
        def pressed(self, vk):
            return bool(self.user.GetAsyncKeyState(vk) & 0x8000)
        def poll(self):
            if not self.user: return
            now = time.monotonic()
            bits = self.key.split('+'); key = bits[-1]
            vk = 0x6f + int(key[1:]) if key.startswith('F') and len(key)>1 else ord(key)
            mods = {'Ctrl': 0x11, 'Shift': 0x10, 'Alt': 0x12}
            down = self.pressed(vk) and all(self.pressed(v) == (m in bits[:-1]) for m,v in mods.items())
            rising = down and not self.down; self.down = down
            hwnd = self.foreground_game()
            if self.phase and hwnd != self.game:
                self.phase = None
                return
            if self.phase and now > self.deadline:
                self.phase = None
                self.clear_result(); self.status.setText('No weapon text received. Hover a weapon and try again, or use Paste weapon.'); self.show_result()
                return
            if self.phase == 'release':
                if self.pressed(vk) or any(self.pressed(v) for v in mods.values()): return
                self.sequence = self.user.GetClipboardSequenceNumber()
                try:
                    _send(vk=0x11)
                    try: _tap(0x43)
                    finally: _send(vk=0x11, flags=2)
                except OSError as exc:
                    self.phase = None; self.clear_result(); self.status.setText(str(exc)); self.show_result(); return
                self.phase = 'clipboard'; self.deadline = now + 1.5
            elif self.phase == 'clipboard':
                if self.user.GetClipboardSequenceNumber() != self.sequence:
                    self.phase = None
                    self.accept_item(QApplication.clipboard().text())
            elif rising and hwnd:
                self.game = hwnd; self.phase = 'release'; self.deadline = now + 2.5
        def shutdown(self):
            if self.position_timer.isActive():
                self.position_timer.stop(); self.save_position()
            self.timer.stop(); self.phase = None; self.hide()

    return Checker()
