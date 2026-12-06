"""Local, literal item comparison. No character simulation or gear automation."""
import re
from collections import defaultdict
from decimal import Decimal

SLOTS = ('Helmet', 'Body Armour', 'Gloves', 'Boots', 'Belt', 'Amulet',
         'Ring 1', 'Ring 2', 'Main Hand', 'Off Hand', 'Charm 1', 'Charm 2', 'Charm 3')
KEYS = [f'{mod}+{key}' for mod in ('Ctrl', 'Ctrl+Shift')
        for key in list('ABEFGHIJKLMNOPQRSTUWYZ') + [f'F{i}' for i in range(1, 13)]]
NUMBER = re.compile(r'(?<![\w.])[-+]?\d+(?:\.\d+)?')
ROLL = re.compile(r'(?<=\d)\([-+]?\d+(?:\.\d+)?(?:\s*-\s*[-+]?\d+(?:\.\d+)?)?\)')
ANNOTATION = re.compile(r'\s*\((?:augmented|implicit|crafted|enchant|fractured)\)', re.I)
CLASSES = {
    'Helmet': {'helmets'}, 'Body Armour': {'body armours', 'body armour'},
    'Gloves': {'gloves'}, 'Boots': {'boots'}, 'Belt': {'belts'},
    'Amulet': {'amulets'}, 'Ring 1': {'rings'}, 'Ring 2': {'rings'},
    'Charm 1': {'charms'}, 'Charm 2': {'charms'}, 'Charm 3': {'charms'},
}
WEAPONS = {'bows', 'crossbows', 'wands', 'staves', 'staffs', 'quarterstaves',
           'sceptres', 'spears', 'flails', 'daggers', 'claws', 'one hand maces',
           'two hand maces', 'one hand swords', 'two hand swords', 'one hand axes',
           'two hand axes', 'foci', 'shields', 'quivers', 'bucklers'}

def parse_item(raw):
    if not isinstance(raw, str) or len(raw) > 50000:
        raise ValueError('Copy a single item from POE2.')
    blocks = re.split(r'(?m)^\s*-{4,}\s*$', raw.replace('\r', '').strip())
    header = blocks[0].splitlines()
    if len(header) < 3 or not header[0].startswith('Item Class: ') or not header[1].startswith('Rarity: '):
        raise ValueError('No English POE2 item text found. Hover an item and try again.')
    if header[1].split(':', 1)[1].strip() not in ('Normal', 'Magic', 'Rare', 'Unique'):
        raise ValueError('Select an equipment item, not currency or a gem.')
    category = header[0].split(':', 1)[1].strip()
    if category.casefold() not in WEAPONS.union(*CLASSES.values()):
        raise ValueError('Unsupported equipment class: ' + category)
    stats, requirements = [], []
    for block in blocks[1:]:
        for line in block.splitlines():
            line = line.strip()
            if not line or line.startswith('{') or line.startswith(('Item Level:', 'Note:')):
                continue
            if line.startswith(('Requires:', 'Requirements:', 'Level:', 'Str:', 'Dex:', 'Int:')):
                requirements.append(line)
                continue
            line = ANNOTATION.sub('', ROLL.sub('', line))
            stats.append(line)
    return {'name': ' / '.join(header[2:]), 'class': category,
            'stats': stats, 'requirements': requirements}

def fits(slot, item):
    category = item['class'].casefold()
    return category in CLASSES.get(slot, WEAPONS)

def stat_key(line):
    # Preserve wording and units; normalize only actual numeric values.
    # A damage range uses a separator, not a negative second endpoint.
    line = re.sub(r'(?<=\d)-(?=\d)', ' to ', line)
    return NUMBER.sub('#', line).casefold(), [Decimal(n.group()) for n in NUMBER.finditer(line)]

def compare(old, new):
    groups = [defaultdict(list), defaultdict(list)]
    for group, item in zip(groups, (old, new)):
        for line in item['stats']:
            key, nums = stat_key(line)
            group[key].append((line, nums))
    rows = []
    for key in dict.fromkeys([*groups[0], *groups[1]]):
        left, right = groups[0][key], groups[1][key]
        if len(left) == len(right) == 1:
            a, x = left[0]; b, y = right[0]
            if a == b:
                change = 'Unchanged'
            elif x and len(x) == len(y):
                change = ' / '.join(f'{v-u:+f}' for u, v in zip(x, y))
            else:
                change = 'Changed'
            rows.append((a, b, change))
        elif left and right:
            a = '\n'.join(t[0] for t in left); b = '\n'.join(t[0] for t in right)
            rows.append((a, b, 'Unchanged' if a == b else 'Changed (multiple lines)'))
        else:
            rows.extend((t[0], '', 'Removed') for t in left)
            rows.extend(('', t[0], 'Added') for t in right)
    return rows

def create_checker(owner, title_bar):
    import sys
    import time
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QComboBox, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
        QApplication, QDialog, QDialogButtonBox, QPlainTextEdit, QMessageBox,
        QSizeGrip)
    from chat_macros import _send, _tap

    class Checker(QWidget):
        def __init__(self):
            super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self.owner = owner
            self.setWindowTitle('Yogiz POE2 Overlay | Item Upgrade Checker')
            self.setProperty('opaqueInteractive', True)
            self.setStyleSheet('QWidget{background:#202020;color:white;} QPushButton,QComboBox,QPlainTextEdit{background:#383838;color:white;border:1px solid #666;padding:5px;} QTableWidget{background:#252525;color:white;gridline-color:#555;} QHeaderView::section{background:#383838;color:white;padding:5px;}')
            self.resize(850, 540)
            self.setMinimumSize(500, 320)
            self.items = owner.s.get('equipped_items', {})
            if not isinstance(self.items, dict): self.items = {}
            self.key = owner.s.get('upgrade_hotkey', 'Ctrl+F')
            if self.key not in KEYS: self.key = 'Ctrl+F'
            self.armed = None
            self.candidate = None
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
            layout.addWidget(title_bar(self, 'Yogiz POE2 Overlay | Item Upgrade Checker'))
            row = QHBoxLayout()
            row.addWidget(QLabel('Compare slot'))
            self.slot = QComboBox(); self.slot.addItems(SLOTS)
            saved_slot = owner.s.get('upgrade_slot', 'Ring 1')
            self.slot.setCurrentText(saved_slot if saved_slot in SLOTS else 'Ring 1')
            row.addWidget(self.slot, 1)
            self.bind = QComboBox(); self.bind.addItems(KEYS); self.bind.setCurrentText(self.key)
            row.addWidget(QLabel('Keybind')); row.addWidget(self.bind)
            layout.addLayout(row)
            row = QHBoxLayout()
            for label, fn in [('Save Equipped (hover)', self.arm), ('Paste Equipped', lambda: self.paste(True)), ('Paste New Item', lambda: self.paste(False)), ('Clear Slot', self.clear_slot)]:
                button = QPushButton(label); button.clicked.connect(fn); row.addWidget(button)
            layout.addLayout(row)
            self.status = QLabel(); self.status.setWordWrap(True); self.status.setTextFormat(Qt.PlainText); layout.addWidget(self.status)
            self.names = QLabel(); self.names.setWordWrap(True); self.names.setTextFormat(Qt.PlainText); layout.addWidget(self.names)
            self.table = QTableWidget(0, 3)
            self.table.setHorizontalHeaderLabels(['Equipped item', 'New item', 'Change'])
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setEditTriggers(QTableWidget.NoEditTriggers)
            self.table.setWordWrap(True); layout.addWidget(self.table, 1)
            self.requirements = QLabel(); self.requirements.setWordWrap(True); self.requirements.setTextFormat(Qt.PlainText); layout.addWidget(self.requirements)
            note = QLabel('Literal item stats only. Green/red indicate numeric increases/decreases or added/removed lines, not overall build quality. Update saved gear after equipping an upgrade.')
            note.setWordWrap(True); layout.addWidget(note)
            row = QHBoxLayout(); row.addStretch(); row.addWidget(QSizeGrip(self)); layout.addLayout(row)
            self.slot.currentTextChanged.connect(self.slot_changed)
            self.bind.currentTextChanged.connect(self.key_changed)
            self.timer = QTimer(self); self.timer.setInterval(35); self.timer.timeout.connect(self.poll)
            self.render()
            self.status.setText('Save equipped gear first. Hover a new item and press ' + self.key + '.')
        def set_enabled(self, enabled):
            if enabled:
                if not self.timer.isActive(): self.down = True; self.timer.start()
            else:
                self.timer.stop(); self.phase = None; self.armed = None; self.down = False; self.hide()
        def open(self):
            if not owner.feature('upgrade'): return
            self.show(); self.raise_(); self.activateWindow()
        def slot_changed(self, slot):
            self.armed = None
            owner.s['upgrade_slot'] = slot; owner.save(); self.render()
        def key_changed(self, key):
            self.key = key; self.phase = None; self.down = True
            owner.s['upgrade_hotkey'] = key; owner.save()
            self.status.setText('Shortcut saved: ' + key + '. Choose a different shortcut if it conflicts with the game or Price Checker.')
        def arm(self):
            self.armed = self.slot.currentText()
            self.status.setText('Saving ' + self.armed + ': return to POE2, hover the equipped item and press ' + self.key + '.')
        def clear_slot(self):
            slot = self.slot.currentText()
            if QMessageBox.question(self, 'Clear equipped item', 'Clear saved ' + slot + '?') == QMessageBox.Yes:
                self.items.pop(slot, None); self.armed = None; self.persist(); self.render()
        def persist(self):
            owner.s['equipped_items'] = self.items; owner.save()
        def paste(self, equipped):
            dlg = QDialog(self); dlg.setProperty('opaqueInteractive', True)
            dlg.setWindowTitle('Yogiz POE2 Overlay | Paste item'); dlg.resize(520, 360)
            layout = QVBoxLayout(dlg); layout.addWidget(QLabel('Copy the item in POE2 with Ctrl+C, then paste its text below.'))
            edit = QPlainTextEdit(); layout.addWidget(edit)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); layout.addWidget(buttons)
            if dlg.exec():
                self.armed = self.slot.currentText() if equipped else None
                self.accept_item(edit.toPlainText())
        def accept_item(self, raw):
            try:
                item = parse_item(raw)
                if self.armed:
                    slot = self.armed
                    if not fits(slot, item): raise ValueError('Item class does not match ' + slot + '.')
                    self.items[slot] = raw; self.armed = None; self.persist()
                    self.candidate = None
                    self.status.setText('Saved equipped ' + slot + '.')
                else:
                    self.candidate = item
                    slot = self.slot.currentText()
                    if not fits(slot, item):
                        matches = [s for s in SLOTS if fits(s, item)]
                        saved = [s for s in matches if s in self.items]
                        if len(saved) == 1: self.slot.setCurrentText(saved[0])
                        elif len(matches) == 1: self.slot.setCurrentText(matches[0])
                    self.status.setText('New item captured. Select the correct equipped slot to compare.')
                self.render(); self.show(); self.raise_()
            except ValueError as exc:
                self.status.setText(str(exc)); self.show(); self.raise_()
        def render(self):
            slot = self.slot.currentText()
            try: old = parse_item(self.items[slot])
            except (KeyError, ValueError): old = None
            new = self.candidate
            self.names.setText('Equipped ' + slot + ': ' + (old['name'] if old else 'Not saved') + '\nNew: ' + (new['name'] if new else 'Not captured'))
            self.table.setRowCount(0); self.requirements.clear()
            if not old or not new: return
            if not fits(slot, new):
                self.requirements.setText('New item does not match this slot. Select a matching slot.'); return
            rows = compare(old, new)
            self.table.setRowCount(len(rows))
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    cell = QTableWidgetItem(value)
                    if j == 2:
                        from PySide6.QtGui import QColor
                        if value == 'Added': cell.setForeground(QColor('#83d6a0'))
                        elif value == 'Removed': cell.setForeground(QColor('#ff9999'))
                        elif re.fullmatch(r'\+\d+(?:\.\d+)?(?: / \+\d+(?:\.\d+)?)*', value) and any(Decimal(v) > 0 for v in value.split(' / ')): cell.setForeground(QColor('#83d6a0'))
                        elif re.fullmatch(r'-\d+(?:\.\d+)?(?: / -\d+(?:\.\d+)?)*', value): cell.setForeground(QColor('#ff9999'))
                    self.table.setItem(i, j, cell)
            self.table.resizeRowsToContents()
            self.requirements.setText('Requirements (not evaluated): ' + ('; '.join(old['requirements']) or 'Not listed') + ' → ' + ('; '.join(new['requirements']) or 'Not listed'))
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
            if self.phase and (now > self.deadline or hwnd != self.game):
                self.phase = None
                self.status.setText('Capture cancelled or timed out. Hover an item and try again, or use Paste New Item.')
                return
            if self.phase == 'release':
                if self.pressed(vk) or any(self.pressed(v) for v in mods.values()): return
                self.sequence = self.user.GetClipboardSequenceNumber()
                try:
                    _send(vk=0x11)
                    try: _tap(0x43)
                    finally: _send(vk=0x11, flags=2)
                except OSError as exc:
                    self.phase = None; self.status.setText(str(exc)); return
                self.phase = 'clipboard'; self.deadline = now + 1.5
            elif self.phase == 'clipboard':
                if self.user.GetClipboardSequenceNumber() != self.sequence:
                    self.phase = None
                    self.accept_item(QApplication.clipboard().text())
            elif rising and hwnd:
                self.game = hwnd; self.phase = 'release'; self.deadline = now + 2.5
        def shutdown(self):
            self.timer.stop(); self.phase = None; self.hide()

    return Checker()
