"""Local incoming-whisper detection and independent notification audio."""
import math
import os
import re
import struct
import time
import wave
from pathlib import Path

# Match the chat payload, not a mention of @From inside another chat message.
INCOMING = re.compile(rb'^\s*(?:\xef\xbb\xbf)?\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2}\s+\d+\s+[0-9a-fA-F]+\s+\[INFO Client \d+\]\s+@From\s+[^:\r\n]+:', re.I)

WHISPER = re.compile(rb'^\s*(?:\xef\xbb\xbf)?\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2}\s+\d+\s+[0-9a-fA-F]+\s+\[INFO Client \d+\]\s+@(?:(From|To)\s+)?(?:<[^>\r\n]+>\s*)?([^:\s<>]+):', re.I)
LAST = re.compile(r'(?<![\w@])@last(?![\w@])', re.I)

def whisper_player(line):
    match = WHISPER.match(line)
    if not match:
        return None
    try:
        name = match.group(2).decode('utf-8')
    except UnicodeDecodeError:
        return None
    if not all(ch.isalnum() or ch == '_' for ch in name):
        return None
    return name

def resolve_last(command, player):
    if not LAST.search(command):
        return command
    if not player:
        raise ValueError('No recent whisper. Send or receive a whisper in POE2 first.')
    # A leading @last is a whisper address; slash commands need a bare name.
    return LAST.sub(lambda m: ('@' if m.start() == 0 else '') + player, command)

def is_incoming(line):
    return bool(INCOMING.match(line))

class WhisperTail:
    """Read only appended complete lines. Never retain chat history."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.last_player = None
        self.path = None
        self.identity = None
        self.offset = 0
        self.pending = b''
        self.discard = False

    def poll(self, filename):
        filename = Path(filename)
        with filename.open('rb') as stream:
            stat = os.fstat(stream.fileno())
            identity = (stat.st_dev, stat.st_ino)
            if self.path != filename or self.identity != identity or stat.st_size < self.offset:
                self.last_player = None
                self.path, self.identity = filename, identity
                self.offset = stat.st_size
                self.pending = b''
                self.discard = False
                if self.offset:
                    stream.seek(self.offset - 1)
                    self.discard = stream.read(1) != b'\n'
                return 0
            stream.seek(self.offset)
            raw = stream.read(256 * 1024)
            self.offset = stream.tell()
        if self.discard:
            _, sep, raw = raw.partition(b'\n')
            if not sep:
                return 0
            self.discard = False
        lines = (self.pending + raw).split(b'\n')
        self.pending = lines.pop()
        if len(self.pending) > 65536:
            self.pending = b''
            self.discard = True
        for line in lines:
            player = whisper_player(line)
            if player:
                self.last_player = player
        return sum(is_incoming(line) for line in lines)

def make_chime(filename):
    """Original two-tone chime with short fades, no external audio assets."""
    rate = 22050
    frames = bytearray()
    for freq in (880, 1175):
        n = int(rate * .19)
        for i in range(n):
            envelope = min(1, i / (rate * .012), (n - i) / (rate * .045))
            value = int(25000 * envelope * math.sin(2 * math.pi * freq * i / rate))
            frames.extend(struct.pack('<h', value))
        frames.extend(b'\0\0' * int(rate * .045))
    with wave.open(str(filename), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(frames)

def create_control(owner, root):
    # Import audio lazily so a missing multimedia backend cannot prevent startup.
    from PySide6.QtCore import QObject, QTimer, Qt, QUrl
    from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
        QPushButton, QSlider, QFileDialog, QDialogButtonBox, QFormLayout)

    class WhisperControl(QObject):
        def __init__(self):
            super().__init__(owner)
            self.root = Path(root)
            self.tail = WhisperTail()
            self.player = None
            self.audio = None
            self.last_alert = 0.0
            self.count = 0
            self.status = 'Disabled'
            self.audio_status = ''
            self.config = {'enabled': False, 'volume': 65, 'sound': '', 'log': ''}
            saved = owner.s.get('whisper_control')
            if isinstance(saved, dict):
                self.config.update({k: saved[k] for k in self.config if k in saved})
            try:
                self.config['volume'] = max(0, min(100, int(self.config['volume'])))
            except (ValueError, TypeError):
                self.config['volume'] = 65
            for k in ('sound', 'log'):
                if not isinstance(self.config[k], str):
                    self.config[k] = ''
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.poll)
            self.limit = QTimer(self)
            self.limit.setSingleShot(True)
            self.limit.timeout.connect(self.stop_audio)
            self.apply()

        def apply(self):
            if not self.config['enabled']:
                self.stop_audio()
            self.poll()
            self.timer.start(250)

        def resolve_command(self, command):
            return resolve_last(command, self.tail.last_player)

        def stop_audio(self):
            self.limit.stop()
            if self.player is not None:
                self.player.stop()

        def play(self, sound, volume):
            self.audio_status = ''
            self.stop_audio()
            if volume <= 0:
                self.audio_status = 'Volume is muted.'
                return
            try:
                if self.player is None:
                    from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
                    self.audio = QAudioOutput(self)
                    self.player = QMediaPlayer(self)
                    self.player.setAudioOutput(self.audio)
                    self.player.errorOccurred.connect(self.audio_error)
                target = Path(sound) if sound else self.root / 'whisper-chime.wav'
                if not target.is_file():
                    if sound:
                        self.audio_status = 'Custom sound missing. Using built-in chime.'
                    target = self.root / 'whisper-chime.wav'
                    if not target.is_file():
                        make_chime(target)
                self.audio.setVolume(volume / 100.0)
                url = QUrl.fromLocalFile(str(target.resolve()))
                if self.player.source() != url:
                    self.player.setSource(url)
                else:
                    self.player.setPosition(0)
                self.player.play()
                self.limit.start(10000)
            except Exception as exc:
                self.audio_status = 'Sound unavailable: ' + type(exc).__name__

        def audio_error(self, error, message):
            self.audio_status = 'Cannot play selected audio. Try a WAV file or the built-in sound.'

        def poll(self):
            filename = self.config['log'] or getattr(owner.guide, 'log', None)
            if not filename:
                self.tail.reset()
                self.status = 'Waiting for POE2 Client.txt. Select it in Whisper Control if needed.'
                return
            try:
                count = self.tail.poll(filename)
                self.status = 'Listening for whispers' if self.config['enabled'] else 'Tracking @last (sound alerts disabled)'
                if count and self.config['enabled']:
                    self.count += count
                    now = time.monotonic()
                    if now - self.last_alert >= .5:
                        self.last_alert = now
                        self.play(self.config['sound'], self.config['volume'])
            except OSError:
                self.tail.reset()
                self.status = 'Cannot read Client.txt. Waiting for it to become available.'

        def shutdown(self):
            self.timer.stop()
            self.stop_audio()
            self.tail.reset()

        def settings(self):
            dlg = QDialog(owner)
            dlg.setProperty('opaqueInteractive', True)
            dlg.setWindowTitle('Yogiz POE2 Overlay | Whisper Control & Sound')
            dlg.resize(510, 350)
            dlg.setStyleSheet('QDialog {background:#202020;color:white;} QLabel {color:white;} QPushButton {background:#383838;color:white;border:1px solid #666;padding:7px;} QPushButton:checked {background:#345b45;} QSlider::groove:horizontal {height:6px;background:#666;} QSlider::handle:horizontal {width:16px;margin:-5px 0;background:#eee;border-radius:7px;}')
            layout = QVBoxLayout(dlg)
            info = QLabel('Play a separate alert when POE2 logs an incoming whisper. No messages or audio are uploaded. English @From log entries are supported.')
            info.setWordWrap(True)
            layout.addWidget(info)
            form = QFormLayout()
            layout.addLayout(form)
            enabled = QPushButton()
            enabled.setCheckable(True)
            enabled.setChecked(bool(self.config['enabled']))
            enabled.setText('Enabled' if enabled.isChecked() else 'Disabled')
            enabled.toggled.connect(lambda checked: enabled.setText('Enabled' if checked else 'Disabled'))
            form.addRow('Whisper alerts', enabled)
            volume = QSlider(Qt.Horizontal)
            volume.setRange(0, 100)
            volume.setValue(self.config['volume'])
            volume_label = QLabel(str(volume.value()) + '%')
            volume.valueChanged.connect(lambda value: volume_label.setText(str(value) + '%'))
            row = QHBoxLayout()
            row.addWidget(volume, 1)
            row.addWidget(volume_label)
            form.addRow('Alert volume', row)
            draft = {'sound': self.config['sound'], 'log': self.config['log']}
            sound_label = QLabel()
            log_label = QLabel()
            for label in (sound_label, log_label):
                label.setTextFormat(Qt.PlainText)
                label.setWordWrap(True)
            def labels():
                sound_label.setText(Path(draft['sound']).name if draft['sound'] else 'Built-in chime')
                log_label.setText(draft['log'] or 'Automatic (shared POE2 log discovery)')
            labels()
            form.addRow('Sound', sound_label)
            def choose_sound():
                selected, _ = QFileDialog.getOpenFileName(dlg, 'Choose notification sound', '', 'Audio (*.wav *.mp3 *.ogg *.flac *.m4a);;All files (*)')
                if selected:
                    draft['sound'] = selected
                    labels()
            def default_sound():
                draft['sound'] = ''
                labels()
            row = QHBoxLayout()
            for title, fn in [('Choose sound file', choose_sound), ('Use built-in sound', default_sound), ('Test Sound', lambda: self.play(draft['sound'], volume.value()))]:
                button = QPushButton(title)
                button.setAutoDefault(False)
                button.clicked.connect(fn)
                row.addWidget(button)
            layout.addLayout(row)
            form.addRow('Game log', log_label)
            def choose_log():
                selected, _ = QFileDialog.getOpenFileName(dlg, 'Select POE2 Client.txt', '', 'Client log (Client.txt);;Text files (*.txt)')
                if selected:
                    draft['log'] = selected
                    labels()
            def auto_log():
                draft['log'] = ''
                labels()
            row = QHBoxLayout()
            for title, fn in [('Select Client.txt', choose_log), ('Auto-detect log', auto_log)]:
                button = QPushButton(title)
                button.setAutoDefault(False)
                button.clicked.connect(fn)
                row.addWidget(button)
            layout.addLayout(row)
            status = QLabel()
            status.setTextFormat(Qt.PlainText)
            status.setWordWrap(True)
            layout.addWidget(status)
            def refresh():
                status.setText(self.status + '\nIncoming whispers this session: ' + str(self.count) + ('\n' + self.audio_status if self.audio_status else ''))
            refresh()
            timer = QTimer(dlg)
            timer.timeout.connect(refresh)
            timer.start(250)
            note = QLabel('Save to apply changes. Volume is limited by your Windows audio mixer. Custom sounds play for up to 10 seconds.')
            note.setWordWrap(True)
            layout.addWidget(note)
            buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addWidget(buttons)
            accepted = dlg.exec()
            timer.stop()
            self.stop_audio()
            if accepted:
                self.config.update(draft, enabled=enabled.isChecked(), volume=volume.value())
                owner.s['whisper_control'] = dict(self.config)
                owner.save()
                self.apply()

    return WhisperControl()
