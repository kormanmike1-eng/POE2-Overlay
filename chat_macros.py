"""Optional POE2 chat macro bar. Each manual activation sends one chat line.

No screen-reading, game memory access, timed commands or macro sequences.
"""
import ctypes
import json
import os
import re
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QObject, Signal, QTimer, QSize
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QToolButton,
    QDialog, QFormLayout, QLineEdit, QComboBox, QPushButton, QListWidget,
    QDialogButtonBox, QMessageBox, QCheckBox, QPlainTextEdit)

ICONS = [('🏠', 'House'), ('💬', 'Chat'), ('👥', 'Party'), ('✉', 'Whisper'),
         ('💀', 'Skull'), ('⌛', 'Time'), ('🧭', 'Compass'), ('📜', 'Scroll'),
         ('⚔', 'Swords'), ('⭐', 'Star'), ('🔎', 'Search'), ('🎮', 'Game'),
         ('🔔', 'Bell'), ('🛡', 'Shield'), ('📍', 'Pin'), ('🚪', 'Exit'),
         ('⚡', 'Lightning'), ('✦', 'Spark'), ('☑', 'Check'), ('🔧', 'Tools')]
ICONS += [('💰', 'Currency'), ('💎', 'Gem'), ('🗺', 'Map'), ('🔥', 'Fire'), ('❄', 'Ice'), ('🎯', 'Target'), ('🏆', 'Trophy'), ('🧪', 'Flask'), ('📦', 'Stash'), ('🤝', 'Trade')]
ART = {"tft":"<circle cx=\"32\" cy=\"32\" r=\"27\" fill=\"#211b17\" stroke=\"#b9904d\" stroke-width=\"3\"/><path d=\"M9 30L14 9 22 20 30 3 37 19 47 8 55 30 48 39 16 39Z\" fill=\"#e28a26\"/><path d=\"M13 27L21 15 27 27 35 12 43 27 51 18 51 33H13Z\" fill=\"#ffd479\"/><rect x=\"8\" y=\"26\" width=\"48\" height=\"22\" rx=\"5\" fill=\"#30281d\"/><text x=\"32\" y=\"42\" font-family=\"Arial\" font-weight=\"bold\" font-size=\"19\" text-anchor=\"middle\" fill=\"#fff4d5\">TFT</text>","mirror":"<path d=\"M32 3L43 10 55 10 54 23 62 32 54 42 55 54 42 54 32 62 22 54 9 54 10 42 2 32 10 22 9 10 22 10Z\" fill=\"#9a7947\" stroke=\"#d5c292\" stroke-width=\"2\"/><ellipse cx=\"32\" cy=\"32\" rx=\"20\" ry=\"24\" fill=\"url(#silver)\" stroke=\"#4b3e36\" stroke-width=\"3\"/><path d=\"M19 40L37 13 44 18 24 48Z\" fill=\"#e5eaff\" opacity=\".65\"/>","divine":"<path d=\"M13 25Q7 10 23 5Q38 -1 49 11L54 25 49 42 38 58 24 57 15 43Z\" fill=\"url(#silver)\" stroke=\"#504a43\" stroke-width=\"2\"/><path d=\"M12 23Q16 6 31 10T51 24M14 17Q28 1 43 13M19 25L28 28 34 25 45 25M19 30L28 31M37 31L46 29M33 29L29 40 36 41M25 46Q33 43 41 46M28 50L37 50\" fill=\"none\" stroke=\"#514b44\" stroke-width=\"3\" stroke-linecap=\"round\"/>","gold":"<g fill=\"#a96b12\" stroke=\"#ffe08a\" stroke-width=\"1.5\"><ellipse cx=\"21\" cy=\"47\" rx=\"17\" ry=\"8\"/><ellipse cx=\"21\" cy=\"41\" rx=\"17\" ry=\"8\"/><ellipse cx=\"21\" cy=\"35\" rx=\"17\" ry=\"8\"/><ellipse cx=\"44\" cy=\"49\" rx=\"16\" ry=\"8\"/><ellipse cx=\"44\" cy=\"43\" rx=\"16\" ry=\"8\"/><ellipse cx=\"38\" cy=\"27\" rx=\"15\" ry=\"9\" transform=\"rotate(-28 38 27)\" fill=\"#e8b33b\"/><ellipse cx=\"21\" cy=\"35\" rx=\"11\" ry=\"4\" fill=\"#e8b33b\"/><ellipse cx=\"44\" cy=\"43\" rx=\"10\" ry=\"4\" fill=\"#e8b33b\"/></g>","boss":"<path d=\"M16 28Q1 20 5 3L22 19 42 19 59 3Q63 20 48 28\" fill=\"#8c7770\" stroke=\"#d6bba0\" stroke-width=\"2\"/><path d=\"M12 31Q12 12 32 13Q52 12 52 31L46 43 43 56 21 56 18 43Z\" fill=\"#b9aaa0\" stroke=\"#5b4845\" stroke-width=\"3\"/><path d=\"M17 29L29 34 25 41 18 38ZM47 29L35 34 39 41 46 38ZM32 39L27 46H37Z\" fill=\"#421919\"/><path d=\"M24 49V55M32 49V56M40 49V55\" stroke=\"#51423b\" stroke-width=\"3\"/>"}
ICONS += [('tft', 'TFT'), ('mirror', 'Mirror of Kalandra'), ('divine', 'Divine Orb'), ('gold', 'Gold coins'), ('boss', 'Boss skull')]
ICON_SET = {a for a, _ in ICONS}


def macro_icon(key):
    if key not in ART:
        return QIcon()
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64"><defs><linearGradient id="silver" x2="1" y2="1"><stop stop-color="#eee5d7"/><stop offset=".5" stop-color="#9d9da4"/><stop offset="1" stop-color="#514b48"/></linearGradient></defs>' + ART[key] + '</svg>'
    pix = QPixmap()
    pix.loadFromData(svg.encode('utf-8'), 'SVG')
    return QIcon(pix)


def macro_label(key, name):
    return name if key in ART else f'{key} {name}'

DEFAULTS = [
    {'name': 'Hideout', 'command': '/hideout', 'icon': '🏠', 'hotkey': ''},
    {'name': 'Remaining', 'command': '/remaining', 'icon': '💀', 'hotkey': ''},
    {'name': 'Time Played', 'command': '/played', 'icon': '⌛', 'hotkey': ''},
    {'name': 'Deaths', 'command': '/deaths', 'icon': '⚔', 'hotkey': ''},
]
MODS = ['', 'Ctrl+', 'Alt+', 'Shift+', 'Ctrl+Alt+', 'Ctrl+Shift+', 'Alt+Shift+']
HOTKEYS = [''] + [f'{m}F{n}' for m in MODS for n in range(1, 13)]
FILE = Path(__file__).resolve().parent / 'chat_macros.json'


def validate(items):
    if not isinstance(items, list) or len(items) > 18:
        raise ValueError('Use up to 18 chat macros.')
    result = []
    used = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Invalid macro entry.')
        name = str(item.get('name', '')).strip()[:35]
        command = str(item.get('command', '')).strip()
        icon = str(item.get('icon', '💬'))
        hotkey = str(item.get('hotkey', ''))
        channel = str(item.get('discord_channel', '')).strip()
        if not name or not command or '\x00' in command:
            raise ValueError('Each macro needs a name and message.')
        if channel:
            if len(command.encode('utf-16-le')) // 2 > 2000:
                raise ValueError('Discord messages may contain up to 2000 characters.')
        elif len(command) > 180 or '\n' in command or '\r' in command:
            raise ValueError('POE2 commands must be a single line of up to 180 characters.')
        if icon not in ICON_SET:
            icon = '💬'
        if hotkey not in HOTKEYS:
            raise ValueError(f'Unsupported shortcut for {name}.')
        if hotkey and hotkey in used:
            raise ValueError(f'Duplicate shortcut: {hotkey}.')
        used.add(hotkey) if hotkey else None
        channel = str(item.get('discord_channel', '')).strip()
        title = str(item.get('discord_title', '')).strip()
        if channel and (not re.fullmatch(r'https://discord\.com/channels/[0-9]+/[0-9]+', channel) or not title or 'discord' not in title.casefold()):
            raise ValueError('Discord macros require a channel URL and exact Discord window title.')
        result.append({'name': name, 'command': command, 'icon': icon, 'hotkey': hotkey,
                       'discord_channel': channel, 'discord_title': title})
    return result


def load():
    try:
        data = json.loads(FILE.read_text(encoding='utf-8-sig'))
        return {'visible': bool(data.get('visible', False)),
                'x': int(data.get('x', 400)), 'y': int(data.get('y', 65)),
                'macros': validate(data.get('macros', DEFAULTS))}
    except FileNotFoundError:
        return {'visible': False, 'x': 400, 'y': 65, 'macros': [dict(m) for m in DEFAULTS]}
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise ValueError(f'Could not load chat_macros.json: {exc}') from exc


def save(data):
    data = dict(data)
    data['macros'] = validate(data['macros'])
    tmp = FILE.with_suffix('.tmp')
    if FILE.exists():
        from shutil import copy2
        copy2(FILE, FILE.with_name('chat_macros-backup.json'))
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(FILE)


def hotkey_parts(h):
    bits = h.split('+')
    if not re.fullmatch(r'F(?:[1-9]|1[012])', bits[-1]):
        raise ValueError('Invalid hotkey')
    mod = 0
    for s in bits[:-1]:
        mod |= {'Alt': 0x1, 'Ctrl': 0x2, 'Shift': 0x4}[s]
    return mod | 0x4000, 0x70 + int(bits[-1][1:]) - 1  # MOD_NOREPEAT


class HotkeyEvents(QObject):
    triggered = Signal(int)
    unavailable = Signal(str)


class HotkeyListener:
    def __init__(self):
        self.signals = HotkeyEvents()
        self.thread_id = None
        self.thread = None

    def start(self, macros):
        self.stop()
        if sys.platform != 'win32':
            return
        shortcuts = [(i, m['hotkey']) for i, m in enumerate(macros) if m['hotkey']]
        if not shortcuts:
            return
        ready = threading.Event()
        def worker():
            u32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            self.thread_id = k32.GetCurrentThreadId()
            # Create the thread message queue before RegisterHotKey / PostThreadMessage.
            msg = wintypes.MSG()
            u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
            registered = []
            for idx, hotkey in shortcuts:
                modifiers, vk = hotkey_parts(hotkey)
                if u32.RegisterHotKey(None, idx + 200, modifiers, vk):
                    registered.append(idx + 200)
                else:
                    self.signals.unavailable.emit(hotkey)
            ready.set()
            try:
                while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    if msg.message == 0x0312:  # WM_HOTKEY
                        self.signals.triggered.emit(int(msg.wParam) - 200)
            finally:
                for idx in registered:
                    u32.UnregisterHotKey(None, idx)
                self.thread_id = None
        self.thread = threading.Thread(target=worker, daemon=True)
        self.thread.start()
        ready.wait(timeout=2)

    def stop(self):
        if sys.platform == 'win32' and self.thread_id:
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1)
        self.thread = None
        self.thread_id = None


# Windows keyboard event structures. Unicode SendInput only, never paste arbitrary clipboard.
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
                ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                ('dwExtraInfo', ctypes.c_size_t)]
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]
class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [('uMsg', wintypes.DWORD), ('wParamL', wintypes.WORD), ('wParamH', wintypes.WORD)]
class INPUTUNION(ctypes.Union):
    _fields_ = [('ki', KEYBDINPUT), ('mi', MOUSEINPUT), ('hi', HARDWAREINPUT)]
class INPUT(ctypes.Structure):
    _fields_ = [('type', wintypes.DWORD), ('u', INPUTUNION)]


def _send(vk=0, scan=0, flags=0):
    event = INPUT(1, INPUTUNION(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))
    api = ctypes.WinDLL('user32', use_last_error=True).SendInput
    api.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    api.restype = wintypes.UINT
    ctypes.set_last_error(0)
    if api(1, ctypes.byref(event), ctypes.sizeof(INPUT)) != 1:
        raise OSError(f'Windows rejected keyboard input (error {ctypes.get_last_error()}). Run both apps with the same permissions.')


def _tap(vk):
    _send(vk=vk)
    _send(vk=vk, flags=2)


def _type(text):
    # UTF-16 code units, including surrogate pairs for symbols.
    raw = text.encode('utf-16-le')
    for j in range(0, len(raw), 2):
        unit = int.from_bytes(raw[j:j + 2], 'little')
        _send(scan=unit, flags=4)
        _send(scan=unit, flags=6)


def game_window():
    if sys.platform != 'win32':
        return 0
    u32 = ctypes.windll.user32
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def inspect(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        count = u32.GetWindowTextLengthW(hwnd)
        if count < 8:
            return True
        buf = ctypes.create_unicode_buffer(count + 1)
        u32.GetWindowTextW(hwnd, buf, count + 1)
        if 'path of exile 2' in buf.value.casefold():
            found.append(hwnd)
            return False
        return True
    fn = callback_type(inspect)
    u32.EnumWindows(fn, 0)
    return found[0] if found else 0


def send_chat(command, from_hotkey=False):
    if sys.platform != 'win32':
        raise RuntimeError('Chat sending is available on Windows only.')
    command = validate([{'name': 'Command', 'command': command, 'icon': '💬', 'hotkey': ''}])[0]['command']
    hwnd = game_window()
    if not hwnd:
        raise RuntimeError('Path of Exile 2 is not running in a visible window.')
    u32 = ctypes.windll.user32
    current = u32.GetForegroundWindow()
    if from_hotkey and current != hwnd:
        # Hotkeys must never steal focus from another app.
        return False
    if current != hwnd:
        u32.SetForegroundWindow(hwnd)
        time.sleep(.12)
        if u32.GetForegroundWindow() != hwnd:
            raise RuntimeError('Could not focus POE2. Click the game window and try again.')
    _tap(0x0D)
    time.sleep(.055)
    _type(command)
    time.sleep(.035)
    _tap(0x0D)
    return True


def send_discord(item, from_hotkey=False, wait=time.sleep):
    if sys.platform != 'win32':
        raise RuntimeError('Windows only.')
    u32 = ctypes.windll.user32
    game = game_window()
    if from_hotkey and u32.GetForegroundWindow() != game:
        return False
    if not game:
        raise RuntimeError('Open POE2 first.')
    # Always navigate to the configured channel, not a potentially stale title.
    def title_of(hwnd):
        buf = ctypes.create_unicode_buffer(1024)
        u32.GetWindowTextW(hwnd, buf, len(buf))
        return buf.value

    def normalize_title(title):
        import re
        import unicodedata
        title = unicodedata.normalize('NFKC', title)
        title = ''.join(c for c in title if unicodedata.category(c) != 'Cf'
                        and c not in ('\ufe0e', '\ufe0f'))
        title = re.sub(r'^\s*\(\d+\+?\)\s*', '', title)
        return ' '.join(title.split()).casefold()

    def channel_identity(title):
        import re
        # Discord may add decorative emoji to the channel name. Preserve
        # every letter, digit, separator and the complete server name.
        import unicodedata
        title = normalize_title(title)
        if not title.endswith(' - discord') or not title.startswith('#'):
            return None
        title = ''.join(c for c in title if unicodedata.category(c) not in ('So', 'Sk'))
        return re.sub(r'\s*\|\s*', '|', ' '.join(title.split())).replace('# ', '#')

    expected = normalize_title(item['discord_title'])
    identity = channel_identity(expected)
    def matches_title(hwnd):
        actual = title_of(hwnd)
        return bool(expected) and (normalize_title(actual) == expected or
            (identity is not None and channel_identity(actual) == identity))

    def visible_discord_titles():
        titles = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def inspect(window, _):
            if u32.IsWindowVisible(window):
                title = title_of(window)
                if 'discord' in title.casefold():
                    titles.append(title)
            return True
        u32.EnumWindows(callback_type(inspect), 0)
        return '; '.join(titles) or '(none)'

    def matching_windows():
        candidates = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def inspect(window, _):
            if u32.IsWindowVisible(window) and matches_title(window):
                candidates.append(window)
            return True
        callback = callback_type(inspect)
        u32.EnumWindows(callback, 0)
        return candidates

    # Navigate by channel ID even when a matching title already exists.
    os.startfile('discord://-/' + item['discord_channel'].split('https://discord.com/', 1)[1])
    wait(1.0)
    # One user-triggered submission, only while the configured title matches.
    from PySide6.QtWidgets import QApplication
    QApplication.clipboard().setText(item['command'])
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        hwnd = u32.GetForegroundWindow()
        if not matches_title(hwnd):
            candidates = matching_windows()
            if len(candidates) == 1:
                target = candidates[0]
                if u32.IsIconic(target):
                    u32.ShowWindow(target, 9)
                # Attach the caller to both input queues for activation.
                # Never send message input until the target is foreground.
                current = ctypes.windll.kernel32.GetCurrentThreadId()
                foreground = u32.GetForegroundWindow()
                threads = {u32.GetWindowThreadProcessId(w, None)
                           for w in (foreground, target) if w}
                attached = []
                try:
                    for thread in threads - {0, current}:
                        if u32.AttachThreadInput(current, thread, True):
                            attached.append(thread)
                    u32.ShowWindow(target, 5)
                    u32.BringWindowToTop(target)
                    u32.SetForegroundWindow(target)
                    u32.SetActiveWindow(target)
                finally:
                    for thread in reversed(attached):
                        u32.AttachThreadInput(current, thread, False)
                # Windows can deny foreground activation to a background process.
                # A balanced Alt tap can permit a fresh foreground request.
                if u32.GetForegroundWindow() != target and not any(
                        u32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12)):
                    _tap(0x12)
                    u32.SetForegroundWindow(target)
                if u32.GetForegroundWindow() != target:
                    # Ask the shell-style window switcher to activate the verified window.
                    switch = getattr(u32, 'SwitchToThisWindow', None)
                    if switch is not None:
                        switch.argtypes = [wintypes.HWND, wintypes.BOOL]
                        switch.restype = None
                        switch(target, True)
                wait(.2)
                hwnd = u32.GetForegroundWindow()
        if matches_title(hwnd):
            wait(.35)
            def check():
                if u32.GetForegroundWindow() != hwnd or not matches_title(hwnd):
                    raise RuntimeError('Discord focus changed; submission stopped.')
            check()
            # Release of the triggering shortcut is required before injecting keys.
            for _ in range(30):
                if not any(u32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12)):
                    break
                wait(.05)
            else:
                raise RuntimeError('Release modifier keys and retry.')
            check()
            _tap(0x1B)
            check()
            if QApplication.clipboard().text() != item['command']:
                raise RuntimeError('Clipboard changed; submission stopped.')
            _send(vk=0x11)
            try:
                _tap(0x56)
            finally:
                _send(vk=0x11, flags=2)
            wait(.35)
            check()
            _tap(0x0D)
            wait(.15)
            if u32.GetForegroundWindow() == hwnd:
                u32.SetForegroundWindow(game)
            return True
        wait(.1)
    raise RuntimeError(
        'Message copied. Open the intended channel and paste it manually. '
        f'Expected title: {item["discord_title"]}; detected: {title_of(u32.GetForegroundWindow())}; '
        f'Visible Discord titles: {visible_discord_titles()}; matching windows: {len(matching_windows())}'
    )


class MessageResizeHandle(QLabel):
    def __init__(self, editor):
        super().__init__('↕  Drag to resize message box')
        self.editor = editor
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.SizeVerCursor)
        self.setFixedHeight(18)
        self.setStyleSheet('background:#383838;color:#ccc;border:1px solid #555;')
        self.start = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = (event.globalPosition().y(), self.editor.height())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.start is not None and event.buttons() & Qt.LeftButton:
            height = max(100, min(650, int(self.start[1] + event.globalPosition().y() - self.start[0])))
            self.editor.setFixedHeight(height)
            dialog = self.window()
            dialog.resize(dialog.width(), max(dialog.height(), dialog.minimumSizeHint().height()))
            event.accept()

    def mouseReleaseEvent(self, event):
        self.start = None
        event.accept()


class Editor(QDialog):
    def __init__(self, data, parent=None):
        super().__init__(parent)
        from updater import VERSION
        self.setWindowTitle(f'Yogiz Chat Macros | v{VERSION}')
        self.setMinimumSize(760, 540)
        self.setStyleSheet('QDialog{background:#202020;color:white;} QLabel,QCheckBox{color:white;} '
            'QPlainTextEdit,QLineEdit,QListWidget,QComboBox{background:#303030;color:white;border:1px solid #666;padding:4px;} '
            'QComboBox QAbstractItemView{background:#303030;color:#ffffff;selection-background-color:#555555;selection-color:#ffffff;border:1px solid #666;} '
            'QPushButton{background:#333;color:white;border:1px solid #555;padding:6px;}')
        self.items = [dict(m) for m in data['macros']]
        root = QVBoxLayout(self)
        self.show_box = QCheckBox('Show floating macro icon bar')
        self.show_box.setChecked(data['visible'])
        root.addWidget(self.show_box)
        root.addWidget(QLabel('Pick a macro, then edit its name, command, icon or shortcut.'))
        row = QHBoxLayout(); root.addLayout(row)
        left = QVBoxLayout(); row.addLayout(left, 1)
        self.list = QListWidget(); left.addWidget(self.list)
        add = QPushButton('+ Add'); delete = QPushButton('Remove')
        left.addWidget(add); left.addWidget(delete)
        form = QFormLayout(); row.addLayout(form, 3)
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        form.setVerticalSpacing(6)
        self.name = QLineEdit(); self.command = QPlainTextEdit()
        self.command.setStyleSheet('QPlainTextEdit { background-color: #303030; color: #ffffff; border: 1px solid #666; padding: 6px; selection-background-color: #555555; }')
        self.command.viewport().setAutoFillBackground(True)
        self.command.setFont(QFont('Segoe UI', 10))
        self.command.setFixedHeight(150)
        self.command.setPlaceholderText('Enter your Discord message or POE2 chat command here')
        self.icon = QComboBox()
        for emoji, name in ICONS:
            self.icon.addItem(macro_icon(emoji), macro_label(emoji, name), emoji)
        self.hotkey = QComboBox()
        self.hotkey.addItems(HOTKEYS)
        form.addRow('Label', self.name)
        message_panel = QWidget()
        message_layout = QVBoxLayout(message_panel)
        message_layout.setContentsMargins(0, 0, 0, 0)
        message_layout.setSpacing(2)
        message_layout.addWidget(self.command)
        message_layout.addWidget(MessageResizeHandle(self.command))
        form.addRow('Message / Chat Command', message_panel)
        self.discord_channel = QLineEdit()
        self.discord_channel.setPlaceholderText('https://discord.com/channels/server/channel')
        self.discord_title = QLineEdit()
        self.discord_title.setPlaceholderText('Exact Discord window title')
        form.addRow('Discord channel (optional)', self.discord_channel)
        form.addRow('Discord window title', self.discord_title)
        form.addRow('Icon', self.icon)
        form.addRow('Keybind', self.hotkey)
        root.addWidget(QLabel('POE2: one chat line. Use @last for the latest whisper player. Discord: one message to configured channel.'))
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        root.addWidget(buttons)
        buttons.accepted.connect(self.confirm)
        buttons.rejected.connect(self.reject)
        add.clicked.connect(self.add)
        delete.clicked.connect(self.remove)
        self.list.currentRowChanged.connect(self.choose)
        self.discord_channel.textEdited.connect(self.write_current)
        self.discord_title.textEdited.connect(self.write_current)
        self.name.textEdited.connect(self.write_current)
        self.command.textChanged.connect(self.write_current)
        self.icon.currentIndexChanged.connect(self.write_current)
        self.hotkey.currentIndexChanged.connect(self.write_current)
        self._loading = False
        self.populate()

    def populate(self, select=0):
        self.list.clear()
        for m in self.items:
            self.list.addItem(macro_label(m['icon'], m['name']))
            self.list.item(self.list.count()-1).setIcon(macro_icon(m['icon']))
        if self.items:
            self.list.setCurrentRow(min(select, len(self.items) - 1))

    def choose(self, idx):
        self._loading = True
        enabled = 0 <= idx < len(self.items)
        for control in (self.name, self.command, self.icon, self.hotkey, self.discord_channel, self.discord_title):
            control.setEnabled(enabled)
        if enabled:
            m = self.items[idx]
            self.name.setText(m['name'])
            self.command.setPlainText(m['command'])
            self.discord_channel.setText(m.get('discord_channel', ''))
            self.discord_title.setText(m.get('discord_title', ''))
            self.icon.setCurrentIndex(max(0, self.icon.findData(m['icon'])))
            self.hotkey.setCurrentText(m['hotkey'])
        else:
            self.name.clear(); self.command.clear()
        self._loading = False

    def write_current(self, *_):
        if self._loading:
            return
        idx = self.list.currentRow()
        if idx < 0:
            return
        self.items[idx] = {'name': self.name.text(), 'command': self.command.toPlainText(),
                           'icon': self.icon.currentData(), 'hotkey': self.hotkey.currentText(), 'discord_channel': self.discord_channel.text(), 'discord_title': self.discord_title.text()}
        self.list.item(idx).setText(macro_label(self.items[idx]['icon'], self.items[idx]['name']))
        self.list.item(idx).setIcon(macro_icon(self.items[idx]['icon']))

    def add(self):
        if len(self.items) >= 18:
            QMessageBox.information(self, 'Macro limit', 'Maximum of 18 macros.'); return
        self.items.append({'name': 'New macro', 'command': '/remaining', 'icon': '💬', 'hotkey': ''})
        self.populate(len(self.items) - 1)

    def remove(self):
        idx = self.list.currentRow()
        if idx >= 0:
            self.items.pop(idx)
            self.populate(min(idx, len(self.items) - 1))

    def confirm(self):
        try:
            self.items = validate(self.items)
        except ValueError as exc:
            QMessageBox.warning(self, 'Invalid macro', str(exc))
            return
        self.accept()


class Bar(QWidget):
    def __init__(self, owner):
        super().__init__(None)
        self.owner = owner
        self.discord_busy = False
        self.data = load()
        self.listener = HotkeyListener()
        self.listener.signals.triggered.connect(self.on_hotkey)
        self.listener.signals.unavailable.connect(self.warn_hotkey)
        self.setWindowTitle('Yogiz Chat Macros')
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet('QWidget#panel{background:#222;border:1px solid #666;border-radius:6px;} '
            'QToolButton{background:#333;color:white;border:1px solid #444;border-radius:4px;padding:3px;} '
            'QToolButton:hover{background:#555;} QLabel{color:#ddd;}')
        self.move(self.data['x'], self.data['y'])
        self.rebuild()
        self.hotkeys_active = False
        self.focus_timer = QTimer(self)
        self.focus_timer.setInterval(500)
        self.focus_timer.timeout.connect(self.update_hotkeys)
        self.focus_timer.start()
        self.update_hotkeys()
        if self.data['visible']:
            self.show()

    def rebuild(self):
        old = self.layout()
        if old:
            QWidget().setLayout(old)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(3)
        drag = QLabel('⠿'); drag.setCursor(Qt.SizeAllCursor); drag.setToolTip('Drag macro bar')
        drag.mousePressEvent = self.drag_start
        drag.mouseMoveEvent = self.drag_move
        drag.mouseReleaseEvent = self.drag_end
        layout.addWidget(drag)
        for idx, item in enumerate(self.data['macros']):
            btn = QToolButton()
            if item['icon'] in ART:
                btn.setIcon(macro_icon(item['icon']))
                btn.setIconSize(QSize(29, 29))
            else:
                btn.setText(item['icon'])
            btn.setFont(QFont('Segoe UI Emoji', 16))
            btn.setFixedSize(37, 37)
            btn.setToolTip(f"{item['name']}\n{item['command']}\n{item['hotkey'] or 'Click only'}")
            btn.clicked.connect(lambda _checked=False, i=idx: self.activate(i, False))
            layout.addWidget(btn)
        edit = QToolButton(); edit.setText('⚙'); edit.setToolTip('Edit chat macros')
        edit.setFixedSize(26, 37)
        edit.clicked.connect(self.configure)
        layout.addWidget(edit)
        close = QToolButton(); close.setText('×'); close.setToolTip('Hide macro bar')
        close.setFixedSize(20, 37)
        close.clicked.connect(self.hide_bar)
        layout.addWidget(close)
        self.adjustSize()

    def drag_start(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def drag_move(self, event):
        if event.buttons() & Qt.LeftButton and hasattr(self, '_drag'):
            self.move(event.globalPosition().toPoint() - self._drag)

    def drag_end(self, event):
        if hasattr(self, '_drag'):
            del self._drag
            self.persist()

    def persist(self):
        self.data['x'], self.data['y'] = self.x(), self.y()
        save(self.data)

    def hide_bar(self):
        self.data['visible'] = False
        self.persist()
        self.hide()

    def toggle_bar(self):
        self.data['visible'] = not self.data['visible']
        if self.data['visible']:
            self.show(); self.raise_()
        else:
            self.hide()
        self.persist()

    def update_hotkeys(self):
        # Register only when POE2 has keyboard focus, so shortcuts aren't stolen
        # from browsers, editors, or other applications.
        if sys.platform != 'win32':
            return
        hwnd = game_window()
        focused = bool(hwnd and ctypes.windll.user32.GetForegroundWindow() == hwnd)
        if focused != self.hotkeys_active:
            if focused:
                self.listener.start(self.data['macros'])
            else:
                self.listener.stop()
            self.hotkeys_active = focused

    def on_hotkey(self, idx):
        if 0 <= idx < len(self.data['macros']):
            self.activate(idx, True)

    def warn_hotkey(self, hotkey):
        # A key may already be claimed by Windows or another application.
        print(f'Chat macro hotkey unavailable: {hotkey}', file=sys.stderr)

    def activate(self, idx, from_hotkey):
        if self.discord_busy:
            return
        try:
            item = self.data['macros'][idx]
            if item.get('discord_channel'):
                was_visible = self.isVisible()
                self.discord_busy = True
                try:
                    from PySide6.QtCore import QEventLoop
                    def responsive_wait(seconds):
                        loop = QEventLoop()
                        QTimer.singleShot(max(1, int(seconds * 1000)), loop.quit)
                        loop.exec(QEventLoop.ExcludeUserInputEvents)
                    # Check hotkey origin before hiding a window can change focus.
                    if from_hotkey and ctypes.windll.user32.GetForegroundWindow() != game_window():
                        return
                    # Release the topmost overlay before requesting Discord activation.
                    self.hide()
                    responsive_wait(.1)
                    send_discord(item, False, wait=responsive_wait)
                finally:
                    self.discord_busy = False
                    if was_visible and self.data['visible']:
                        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
                        self.show()
                        self.restore_after_discord()
                        QTimer.singleShot(500, self.restore_after_discord)
                        QTimer.singleShot(1200, self.restore_after_discord)
            else:
                command = self.owner.whisper.resolve_command(item['command'])
                send_chat(command, from_hotkey)
        except Exception as exc:
            if not from_hotkey or self.data['macros'][idx].get('discord_channel') or '@last' in self.data['macros'][idx]['command'].casefold():
                QMessageBox.warning(self, 'Chat macro', str(exc))

    def restore_after_discord(self):
        if not self.data['visible'] or sys.platform != 'win32':
            return
        hwnd = game_window()
        if not hwnd or ctypes.windll.user32.GetForegroundWindow() != hwnd:
            return
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.show()
        u32 = ctypes.windll.user32
        u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0, 0x0013)

    def configure(self):
        editor = Editor(self.data, self.owner)
        if editor.exec() != QDialog.Accepted:
            return
        self.data['macros'] = editor.items
        self.data['visible'] = editor.show_box.isChecked()
        self.persist()
        self.rebuild()
        self.listener.stop()
        self.hotkeys_active = False
        self.update_hotkeys()
        if self.data['visible']:
            self.show(); self.raise_()
        else:
            self.hide()

    def shutdown(self):
        self.focus_timer.stop()
        self.listener.stop()
        self.persist()
        self.hide()
