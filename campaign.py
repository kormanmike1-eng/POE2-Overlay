"""Read-only POE2 campaign companion with automated upstream route refresh.

Campaign data is fetched as untrusted TEXT/JSON, never executed.
Player notes and campaign progress are separate local files.
"""
import hashlib
import json
import os
import re
import threading
import time
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from log_discovery import discover
from source_checks import check_sources, patch_key, discover_guy_guides, GUY_GUIDES
from PySide6.QtGui import QFont, QColor, QFontMetrics
from PySide6.QtCore import Qt, QTimer, QObject, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QCheckBox,
    QComboBox, QListWidget, QListWidgetItem, QFileDialog, QMessageBox,
    QInputDialog, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QToolButton, QSizeGrip, QSpinBox, QGraphicsDropShadowEffect, QSizePolicy,
)

ROOT = Path(__file__).resolve().parent
BACKUP = ROOT / 'campaign.json'  # legacy fallback, does NOT contain v1.0 data
CACHE = ROOT / 'campaign_live.json'
STATE = ROOT / 'campaign_state.json'
REMOTE = 'https://poe2speedrun.malura.de/overlay/guide.json'
GITHUB = 'https://raw.githubusercontent.com/kormanmike1-eng/POE2-Overlay/main/guide/guide.json'
OFFICIAL_NEWS = 'https://www.pathofexile.com/news/rss'
CHECK_MS = 6 * 60 * 60 * 1000
USER_AGENT = 'Yogiz-POE2-Overlay/29 (+guide-client; no telemetry)'


def get_bytes(url, limit=2000000):
    if not url.startswith('https://'):
        raise ValueError('HTTPS is required')
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json, application/rss+xml, application/xml;q=0.9'})
    with urllib.request.urlopen(req, timeout=10) as result:
        data = result.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Source returned more than 2 MB')
    return data


def english(x):
    return str(x.get('en', '') if isinstance(x, dict) else x or '').strip()


def validate(d):
    if not isinstance(d, dict):
        raise ValueError('Invalid campaign format')
    if 'steps' in d and 'meta' in d:
        meta = d['meta']
        acts = d.get('acts', [])
        steps = d['steps']
        if not isinstance(meta, dict) or not isinstance(acts, list) or not isinstance(steps, list) or not 5 <= len(steps) <= 2000:
            raise ValueError('Malformed upstream speedrun guide')
        if len(acts) > 30:
            raise ValueError('Too many acts')
        for step in steps:
            if not isinstance(step, dict) or not isinstance(step.get('zone'), str) or not 0 <= len(step['zone']) <= 130:
                raise ValueError('Invalid step')
            if not isinstance(step.get('act'), int) or not 0 <= step['act'] < len(acts):
                raise ValueError('Invalid act index')
            if not english(step.get('text')) or len(english(step['text'])) > 1500:
                raise ValueError('Invalid step text')
            if not isinstance(step.get('tags', []), list):
                raise ValueError('Invalid tags')
        return d
    if 'zones' in d:
        if not isinstance(d.get('version'), str) or not isinstance(d['zones'], list) or not d['zones']:
            raise ValueError('Malformed legacy guide')
        for z in d['zones']:
            if any(not isinstance(z.get(k), str) for k in ('act', 'zone')):
                raise ValueError('Invalid zone')
            if any(not isinstance(z.get(k), list) or not all(isinstance(x, str) for x in z[k]) for k in ('required', 'bonus')):
                raise ValueError('Invalid objectives')
        return d
    raise ValueError('Unknown guide format')


def patch_label(d):
    if 'meta' in d:
        return str(d['meta'].get('patch') or d['meta'].get('league') or 'unknown')
    return str(d.get('version', 'unknown'))


def is_one_point_zero(d):
    p = patch_label(d)
    # Patch 1.0 or 1.0.0; not 0.5.5, 11.0, etc.
    return re.search(r'(?<!\d)1\.0(?:\.\d+)?(?!\d)', p) is not None


def safe_label(s):
    return re.sub(r'\*\*|__|`|<[^>]*>', '', str(s or '')).strip()


def normalize_zone(s):
    s = re.sub(r'^the\s+', '', s.casefold().strip())
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


class UpdateSignals(QObject):
    log_found = Signal(str)
    game_running = Signal(object)
    finished = Signal(bytes, object, str)
    failed = Signal(str)


class Guide(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle('Yogiz Poe2 Overlay | Campaign Guide')
        self.setMinimumSize(220, 150)
        self.setStyleSheet('QLabel{color:white;background:transparent;} QToolButton{background:#292929;color:white;border:0;} QToolButton:hover{background:#555;} QListWidget{background:transparent;color:white;border:0;} QListWidget::item{padding:3px;background:transparent;} QListWidget::item:selected{background:rgba(60,60,60,150);}')
        try:
            self.s = json.loads(STATE.read_text(encoding='utf-8'))
            if not isinstance(self.s, dict): self.s = {}
        except (ValueError, OSError):
            self.s = {}
        self.times = {str(k):float(v) for k,v in self.s.get('act_times',{}).items() if isinstance(v,(int,float)) and v>=0}
        self.timing_act = self.s.get('timing_act','Unassigned')
        self.running = False
        self.game_active = False
        self.dismissed_zone = None
        self.auto_opened = False
        self.zone_confirmed = False
        self.process_busy = False
        self.auto_paused = False
        self.tick_at = time.monotonic()
        self.done = set(self.s.get('done', []))
        self.reward_window = None
        self.reward_act = self.s.get('reward_act')
        self.reward_dismissed = set(self.s.get('reward_dismissed', []))
        self.log = None
        self.offset = 0
        self.pending = b''
        self.last = ''
        self.last_read = None
        self.busy = False
        self.signals = UpdateSignals()
        self.signals.finished.connect(self._updated)
        self.signals.failed.connect(self._failed)
        self.signals.log_found.connect(self.finish_log_scan)
        self.signals.game_running.connect(self.process_result)
        self.scanning_log = False
        try:
            self.data = validate(json.loads(CACHE.read_text(encoding='utf-8')))
        except (ValueError, OSError, KeyError):
            self.data = validate(json.loads(BACKUP.read_text(encoding='utf-8')))
        self.source = 'Live speedrun feed' if 'steps' in self.data else 'Legacy offline fallback'
        self.move(*self.s.get('pos', [550, 80]))
        self.resize(*self.s.get('size', [500, 230]))

        layout = QHBoxLayout(self); layout.setContentsMargins(2,2,2,2); layout.setSpacing(5)
        tools = QVBoxLayout(); tools.setSpacing(2); layout.addLayout(tools)
        for label, tip, fn in [('↑','Previous step',lambda: self.navigate(-1)),('↓','Next step',lambda: self.navigate(1)),('⏱','Act times',self.show_splits),('☆','Permanent rewards',self.show_rewards),('⚙','Campaign settings',self.show_settings),('×','Hide guide',self.hide_guide)]:
            btn = QToolButton(); btn.setText(label); btn.setToolTip(tip); btn.setFixedSize(28,28); btn.setFont(QFont('Segoe UI Symbol',12)); btn.clicked.connect(fn); tools.addWidget(btn)
        tools.addStretch()
        body = QVBoxLayout(); body.setSpacing(3); layout.addLayout(body,1)
        self.heading = QLabel(); self.heading.setTextFormat(Qt.PlainText); self.heading.setWordWrap(True); self.heading.setCursor(Qt.SizeAllCursor)
        self.heading.mousePressEvent = self.drag_start; self.heading.mouseMoveEvent = self.drag_move; self.heading.mouseReleaseEvent = lambda e:self.save()
        header=QHBoxLayout(); header.addWidget(self.heading,1)
        self.log_indicator=QLabel("●"); self.log_indicator.setFixedWidth(18); header.addWidget(self.log_indicator)
        self.clock=QLabel('00:00:00'); self.clock.setToolTip('Total campaign elapsed time'); header.addWidget(self.clock); body.addLayout(header)
        self.tasks = QListWidget(); self.tasks.setWordWrap(True); self.tasks.viewport().setAutoFillBackground(False); self.tasks.itemChanged.connect(self.check); body.addWidget(self.tasks); self.tasks.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.details = QLabel(); self.details.setTextFormat(Qt.PlainText); self.details.setWordWrap(True); body.addWidget(self.details)
        griprow=QHBoxLayout(); griprow.addStretch(); grip=QToolButton(); grip.setText('◢'); grip.setFixedSize(24,24); grip.setCursor(Qt.SizeFDiagCursor); grip.setToolTip('Drag to resize'); grip.mousePressEvent=self.resize_start; grip.mouseMoveEvent=self.resize_drag; grip.mouseReleaseEvent=lambda e:self.save(); griprow.addWidget(grip); body.addStretch(); body.addLayout(griprow)
        self.settings_dialog = QDialog(self); self.settings_dialog.setWindowTitle('Campaign settings'); self.settings_dialog.resize(520,480)
        self.settings_dialog.setStyleSheet('QDialog{background:#202020;color:white;} QLabel,QCheckBox{color:white;} QPushButton,QComboBox,QSpinBox{background:#383838;color:white;padding:5px;}')
        panel=QVBoxLayout(self.settings_dialog)
        self.update_btn=QPushButton('Force Update ↻'); self.update_btn.clicked.connect(lambda: self.check_update(manual=True)); panel.addWidget(self.update_btn)
        self.update_status=QLabel('Checking for the newest route…'); self.update_status.setTextFormat(Qt.PlainText); self.update_status.setWordWrap(True); panel.addWidget(self.update_status)
        self.game_status=QLabel('Looking for POE2 Client.txt…'); self.game_status.setTextFormat(Qt.PlainText); self.game_status.setWordWrap(True); panel.addWidget(self.game_status)
        self.log_details=QLabel(); self.log_details.setTextFormat(Qt.PlainText); self.log_details.setWordWrap(True); self.log_details.setTextInteractionFlags(Qt.TextSelectableByMouse); panel.addWidget(self.log_details)
        btn=QPushButton('Select log file'); btn.clicked.connect(self.pick); panel.addWidget(btn)
        btn=QPushButton('Select installation folder (fallback)'); btn.clicked.connect(self.pick_folder); panel.addWidget(btn)
        btn=QPushButton('Scan for log again'); btn.clicked.connect(self.find_log); panel.addWidget(btn)
        self.follow=QCheckBox('Automatically follow the current zone'); self.follow.setChecked(self.s.get('follow',True)); self.follow.toggled.connect(self.save); panel.addWidget(self.follow)
        self.auto_show=QCheckBox('Automatically open guide in campaign zones'); self.auto_show.setChecked(self.s.get('campaign_auto_open_v2',True)); panel.addWidget(self.auto_show)
        self.mode=QComboBox(); self.mode.addItems(['Fast + permanent rewards','Speedrun: required only']); self.mode.setCurrentIndex(self.s.get('mode',0) if self.s.get('mode',0) in (0,1) else 0); panel.addWidget(self.mode)
        self.zone=QComboBox(); panel.addWidget(self.zone); self.zone.currentIndexChanged.connect(self.render); self.mode.currentIndexChanged.connect(self.on_mode)
        form=QFormLayout(); panel.addLayout(form)
        self.font_size=QSpinBox(); self.font_size.setRange(8,48); self.font_size.setValue(int(self.s.get('font',8))); form.addRow('Font size',self.font_size)
        self.show_tips=QCheckBox('Show boss tips and route hints'); self.show_tips.setChecked(self.s.get('tips',True)); panel.addWidget(self.show_tips)
        self.font_size.valueChanged.connect(self.apply_appearance); self.show_tips.toggled.connect(self.apply_appearance)
        self.reward_alerts=QCheckBox('Warn about unchecked rewards on act transition'); self.reward_alerts.setChecked(self.s.get('reward_alerts',True)); panel.addWidget(self.reward_alerts)
        self.reward_alerts.toggled.connect(self.save)
        self.timer_visible=QCheckBox('Show campaign timer'); self.timer_visible.setChecked(self.s.get('timer_visible',True)); self.timer_visible.toggled.connect(self.timer_visibility); panel.addWidget(self.timer_visible)
        for label,fn in [('Reset timer',self.reset_clock),('Act time breakdown',self.show_splits),('Sources / Patch notes',self.open_sources),('Reset checklist',self.reset),('Done',self.settings_dialog.accept)]:
            btn=QPushButton(label); btn.clicked.connect(fn); panel.addWidget(btn)
        for widget in (self.heading,self.tasks,self.details):
            shadow=QGraphicsDropShadowEffect(widget); shadow.setBlurRadius(5); shadow.setOffset(1,1); shadow.setColor(QColor(0,0,0,255)); widget.setGraphicsEffect(shadow)
        self.apply_appearance()
        self.auto_show.toggled.connect(self.save)
        self.auto_show.toggled.connect(self.sync_visibility)

        saved_index=self.s.get('index',0)
        self.populate()
        self.s['index']=saved_index
        self.restore_zone()
        self.find_log()
        self.clock.setVisible(self.timer_visible.isChecked())
        self.clock_timer=QTimer(self); self.clock_timer.timeout.connect(self.tick); self.clock_timer.start(1000)
        self.process_timer=QTimer(self); self.process_timer.timeout.connect(self.check_process); self.process_timer.start(3000)
        self.check_process()
        self.tick()
        self.log_timer = QTimer(self)
        self.log_timer.timeout.connect(self.poll)
        self.log_timer.start(1000)
        self.discovery_timer = QTimer(self)
        self.discovery_timer.timeout.connect(self.find_log)
        self.discovery_timer.start(15000)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.check_update)
        self.update_timer.start(CHECK_MS)
        QTimer.singleShot(1500, self.check_update)

    @staticmethod
    def fmt(seconds):
        n=int(seconds); return f'{n//3600:02d}:{n//60%60:02d}:{n%60:02d}'

    def tick(self):
        now=time.monotonic()
        if self.running:
            self.times[self.timing_act]=self.times.get(self.timing_act,0)+max(0,now-self.tick_at)
        self.tick_at=now
        self.clock.setText(self.fmt(sum(self.times.values())))
        if self.running: self.save()

    def check_process(self):
        if self.process_busy: return
        self.process_busy=True
        def worker():
            active=None
            try:
                result=subprocess.check_output(['tasklist.exe','/FO','CSV','/NH'],creationflags=0x08000000,timeout=5,text=True,errors='replace')
                active=any(re.match(r'"PathOfExile[^"\\]*\.exe"',line,re.I) for line in result.splitlines())
            except (OSError,subprocess.SubprocessError): pass
            self.signals.game_running.emit(active)
        threading.Thread(target=worker,daemon=True).start()

    def process_result(self,active):
        self.process_busy=False
        self.game_active=active is True
        self.sync_clock()
        self.sync_visibility()

    def sync_visibility(self,*_):
        if not self.auto_show.isChecked(): return
        if getattr(self,'endgame_area',False):
            if self.auto_opened:self.hide();self.auto_opened=False
            return
        known = bool(self.last and any(normalize_zone(z['zone']) == normalize_zone(self.last) for z in self.current_steps()))
        if self.game_active and known and self.log and self.dismissed_zone != normalize_zone(self.last):
            if not self.isVisible(): self.show(); self.auto_opened = True
        elif self.auto_opened and (not self.game_active or not known):
            self.hide(); self.auto_opened = False

    def sync_clock(self):
        should_run=self.game_active and self.zone_confirmed and self.log is not None and not self.auto_paused
        if should_run != self.running:
            self.tick(); self.running=should_run; self.tick_at=time.monotonic(); self.save()
        self.clock.setStyleSheet('color:'+('#83db91' if self.running else '#e8b64e')+';background:transparent;')
        self.clock.setToolTip('Automatically tracking campaign time' if self.running else 'Paused: waiting for game and campaign zone')

    def pause_clock(self):
        self.tick(); self.running=False; self.auto_paused=True; self.save()

    def reset_clock(self):
        if QMessageBox.question(self,'Reset timer','Clear all campaign times?')==QMessageBox.Yes:
            self.tick(); self.times.clear(); self.tick_at=time.monotonic(); self.tick(); self.save()

    def timer_visibility(self,checked):
        self.clock.setVisible(checked); self.save()

    def show_splits(self):
        self.tick()
        dialog=QDialog(self); dialog.setWindowTitle('Campaign timings'); dialog.setMinimumWidth(280)
        dialog.setStyleSheet('QDialog{background:#202020;} QLabel{color:white;} QPushButton{background:#383838;color:white;padding:6px;}')
        layout=QVBoxLayout(dialog); label=QLabel(); layout.addWidget(label)
        def refresh():
            keys=list(dict.fromkeys(['Act '+str(i) for i in range(1,7)]+list(self.times)))
            label.setText('\n'.join(k+':   '+self.fmt(self.times.get(k,0)) for k in keys)+'\n\nTotal time:   '+self.fmt(sum(self.times.values()))+'\n'+('Tracking automatically' if self.running else 'Paused'))
        refresh(); timer=QTimer(dialog); timer.timeout.connect(refresh); timer.start(1000)
        for title,fn in [('Reset times',self.reset_clock),('Close',dialog.accept)]:
            b=QPushButton(title); b.clicked.connect(fn); layout.addWidget(b)
        dialog.exec()

    def log_act(self,zone):
        matches=[z for z in self.current_steps() if normalize_zone(z['zone'])==normalize_zone(zone)]
        if not matches: return
        z=matches[0]
        idx=self.zone.currentIndex(); steps=self.current_steps()
        if 0<=idx<len(steps) and steps[idx] in matches: z=steps[idx]
        act=('Act '+str(z['act']+1)) if 'steps' in self.data else str(z['act'])
        if not act.lower().startswith(('act','interlude')): act='Act '+act
        self.tick(); self.timing_act=act; self.zone_confirmed=True; self.sync_clock()
        previous=self.reward_act
        self.reward_act=act
        if previous and self.act_number(act)>self.act_number(previous)>0 and self.reward_alerts.isChecked():
            if any(k not in self.done and k not in self.reward_dismissed for a,k,t in self.rewards() if self.act_number(a)<self.act_number(act)):
                self.show_rewards(missed=True)
        self.save()

    @staticmethod
    def act_number(act):
        m=re.fullmatch(r'(?:Act )?(\d+)',str(act),re.I)
        return int(m.group(1)) if m else 0

    def rewards(self):
        result=[]
        if 'steps' in self.data:
            for z in self.data['steps']:
                if 'buff' in z.get('tags',[]):
                    result.append((f"Act {z['act']+1}",self.step_key(z),z['zone']+': '+safe_label(english(z['text']))))
        else:
            for z in self.data['zones']:
                for t in z['bonus']:
                    result.append((z['act'],f"{z['act']}|{z['zone']}|{t}",z['zone']+': '+t))
        return list(dict.fromkeys(result))

    def show_rewards(self, missed=False):
        if self.reward_window is not None:
            self.reward_window.hide(); self.reward_window.deleteLater()
        entries=self.rewards()
        if missed:
            entries=[(a,k,t) for a,k,t in entries if 0<self.act_number(a)<self.act_number(self.reward_act) and k not in self.done and k not in self.reward_dismissed]
        w=QWidget(self,Qt.Window|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        self.reward_window=w; w.setAttribute(Qt.WA_TranslucentBackground)
        w.setStyleSheet('QLabel{color:#e8c479;background:transparent;} QListWidget{color:white;background:transparent;border:0;} QToolButton{color:white;background:#292929;}')
        w.setMinimumSize(240,110); w.resize(*self.s.get('reward_size',[420,220])); w.move(*self.s.get('reward_pos',[self.x()+30,self.y()+40]))
        layout=QVBoxLayout(w); row=QHBoxLayout(); layout.addLayout(row)
        title=QLabel('Unchecked earlier-act rewards' if missed else 'Permanent reward checklist'); row.addWidget(title,1)
        title.setCursor(Qt.SizeAllCursor)
        def press(e): w.drag_origin=e.globalPosition().toPoint()-w.pos()
        def move(e):
            if e.buttons() & Qt.LeftButton and hasattr(w,'drag_origin'): w.move(e.globalPosition().toPoint()-w.drag_origin)
        title.mousePressEvent=press; title.mouseMoveEvent=move
        close=QToolButton(); close.setText('×'); row.addWidget(close)
        def dismiss():
            if missed: self.reward_dismissed.update(k for a,k,t in entries if k not in self.done)
            self.s.update(reward_pos=[w.x(),w.y()],reward_size=[w.width(),w.height()]); self.save(); w.hide()
        close.clicked.connect(dismiss)
        tasks=QListWidget(); tasks.setWordWrap(True); tasks.viewport().setAutoFillBackground(False); layout.addWidget(tasks)
        tasks.setFont(QFont('Segoe UI',self.font_size.value()))
        for a,k,t in entries:
            item=QListWidgetItem(f"{a if str(a).startswith('Act') else 'Act '+str(a)} · {t}"); item.setData(Qt.UserRole,k); item.setFlags(item.flags()|Qt.ItemIsUserCheckable); item.setCheckState(Qt.Checked if k in self.done else Qt.Unchecked); item.setForeground(QColor('#83db91')); tasks.addItem(item)
        if not entries: tasks.addItem('No matching reward objectives in the current guide.')
        def changed(item):
            if item.data(Qt.UserRole): self.check(item); self.render()
        tasks.itemChanged.connect(changed)
        hint=QLabel('Check rewards manually after collecting them.'); hint.setWordWrap(True); layout.addWidget(hint)
        griprow=QHBoxLayout(); griprow.addStretch(); grip=QSizeGrip(w); grip.setFixedSize(12,12); griprow.addWidget(grip); layout.addLayout(griprow)
        w.show()

    def show_settings(self):
        self.settings_dialog.show(); self.settings_dialog.raise_(); self.settings_dialog.activateWindow()

    def hide_guide(self):
        self.dismissed_zone=normalize_zone(self.last); self.auto_opened=False
        self.save(); self.settings_dialog.hide(); self.hide()

    def drag_start(self,e):
        if e.button()==Qt.LeftButton: self.drag_offset=e.globalPosition().toPoint()-self.pos()

    def drag_move(self,e):
        if e.buttons() & Qt.LeftButton and hasattr(self,'drag_offset'): self.move(e.globalPosition().toPoint()-self.drag_offset)

    def resize_start(self,e):
        if e.button()==Qt.LeftButton:
            self.resize_origin=e.globalPosition().toPoint(); self.resize_size=self.size()

    def resize_drag(self,e):
        if e.buttons() & Qt.LeftButton and hasattr(self,'resize_origin'):
            delta=e.globalPosition().toPoint()-self.resize_origin
            self.resize(max(220,self.resize_size.width()+delta.x()),max(150,self.resize_size.height()+delta.y()))

    def fit_tasks(self):
        if not hasattr(self,'tasks'): return
        width=max(60,self.tasks.viewport().width()-30)
        fm=QFontMetrics(self.tasks.font())
        height=sum(max(fm.height(),fm.boundingRect(0,0,width,10000,Qt.TextWordWrap,self.tasks.item(i).text()).height())+8 for i in range(self.tasks.count()))+4
        self.tasks.setFixedHeight(min(height, max(45,self.height()-85)))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.fit_tasks()

    def apply_appearance(self,*_):
        font=QFont('Segoe UI',self.font_size.value())
        for w in (self.heading,self.tasks,self.details,self.clock): w.setFont(font)
        self.details.setVisible(self.show_tips.isChecked()); self.fit_tasks()
        if hasattr(self,'log_timer'): self.save()

    def current_steps(self):
        if 'steps' not in self.data:
            return self.data['zones']
        steps = self.data['steps']
        if self.mode.currentIndex() == 0:
            return steps  # retain explicit upstream skip instructions
        # Required-only mode doesn't omit mandatory route steps with optional rewards.
        return [x for x in steps if 'must' in x.get('tags', []) or not any(t in x.get('tags', []) for t in ('optional', 'buff', 'skip'))]

    def step_key(self, step, index=None):
        # Use persistent content key so updates can reorder steps without corrupting progress.
        if 'steps' in self.data:
            text = english(step.get('text'))
            raw = f"{step['zone']}|{text}".casefold()
            return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:20]
        return f"legacy|{step.get('act')}|{step.get('zone')}"

    def populate(self):
        self.zone.blockSignals(True)
        self.zone.clear()
        if 'steps' in self.data:
            acts = self.data.get('acts', [])
            for z in self.current_steps():
                act = acts[z['act']]
                act_label = english(act.get('short', {})) or f"Act {z['act']+1}"
                self.zone.addItem(f"{act_label} · {z['zone']} · {safe_label(english(z['text']))[:52]}")
        else:
            for z in self.current_steps():
                self.zone.addItem(f"{z['act']} · {z['zone']}")
        self.zone.blockSignals(False)
        self._set_banner()
        self.render()

    def _set_banner(self):
        date = self.data.get('meta', {}).get('updated', 'unknown date') if 'meta' in self.data else 'offline fallback'
        label = patch_label(self.data)
        flag = '1.0 SOURCE' if is_one_point_zero(self.data) else '⚠ NOT VERIFIED FOR 1.0'
        self.update_status.setText(f"{flag} | Route: {label} | Updated: {date}\nSource: {self.source}")

    def restore_zone(self):
        idx = int(self.s.get('index', 0))
        self.zone.setCurrentIndex(max(0, min(self.zone.count() - 1, idx)))

    def navigate(self, diff):
        if self.zone.count():
            self.zone.setCurrentIndex(max(0, min(self.zone.count() - 1, self.zone.currentIndex() + diff)))
            self.save()

    def on_mode(self, *_):
        old_zone = self.current_zone()
        self.populate()
        self.select_zone(old_zone, allow_rewind=True)
        self.save()

    def current_zone(self):
        idx = self.zone.currentIndex()
        steps = self.current_steps()
        return steps[idx]['zone'] if 0 <= idx < len(steps) else ''

    def render(self, *_):
        self.tasks.blockSignals(True)
        self.tasks.clear()
        steps = self.current_steps()
        idx = self.zone.currentIndex()
        if 0 <= idx < len(steps):
            z = steps[idx]
            act = f"Act {z['act']+1}" if 'steps' in self.data else z['act']
            self.heading.setText(f"{act} · {z['zone']}")
            if 'steps' in self.data:
                key = self.step_key(z)
                tags=z.get('tags', [])
                prefix,color=('REWARD: ','#83db91') if 'buff' in tags else ('SKIP: ','#ff8585') if 'skip' in tags and 'must' not in tags else ('',' #e8c479'.strip()) if 'must' in tags else ('','#ffffff')
                item = QListWidgetItem(prefix+safe_label(english(z.get('text'))))
                item.setForeground(QColor(color))
                item.setData(Qt.UserRole, key)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if key in self.done else Qt.Unchecked)
                self.tasks.addItem(item)
                hint = safe_label(english(z.get('hint', '')))
                notes = [safe_label(english(n)) for n in z.get('notes', []) if english(n)]
                self.details.setText(('TIP: ' + hint if hint else '') + ('\n' + '\n'.join('• ' + n for n in notes[:4]) if notes else ''))
            else:
                for kind in ['required', 'bonus'] if self.mode.currentIndex() == 0 else ['required']:
                    for t in z[kind]:
                        key = f"{z['act']}|{z['zone']}|{t}"
                        item = QListWidgetItem(('Reward: ' if kind == 'bonus' else '') + t)
                        item.setForeground(QColor('#83db91' if kind=='bonus' else '#e8c479'))
                        item.setData(Qt.UserRole, key)
                        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                        item.setCheckState(Qt.Checked if key in self.done else Qt.Unchecked)
                        self.tasks.addItem(item)
                self.details.setText('')
        else:
            self.details.setText('')
        self.tasks.blockSignals(False)
        self.fit_tasks()
        self.save()

    def check(self, item):
        key = item.data(Qt.UserRole)
        if item.checkState() == Qt.Checked: self.done.add(key)
        else: self.done.discard(key)
        self.save()

    def reset(self):
        if QMessageBox.question(self, 'Reset', 'Clear campaign checklist?') == QMessageBox.Yes:
            self.done.clear(); self.reward_dismissed.clear(); self.render(); self.save()

    def save(self, *_):
        self.s.update(reward_act=self.reward_act,reward_dismissed=sorted(self.reward_dismissed),reward_alerts=self.reward_alerts.isChecked(),act_times=self.times,timing_act=self.timing_act,timer_visible=self.timer_visible.isChecked(),done=sorted(self.done), pos=[self.x(), self.y()], size=[self.width(), self.height()],
                      font=self.font_size.value(), tips=self.show_tips.isChecked(), index=self.zone.currentIndex(), mode=self.mode.currentIndex(), follow=self.follow.isChecked(), auto_show=self.auto_show.isChecked(), campaign_auto_open_v2=self.auto_show.isChecked())
        try:
            tmp = STATE.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.s, ensure_ascii=False, indent=2), encoding='utf-8')
            tmp.replace(STATE)
        except OSError:
            pass

    def log_state(self, state):
        color, label = {'searching':('#e8b64e','Searching for game log'), 'missing':('#ff6666','Log not found or unreadable; retrying'), 'connected':('#75e69a','Log connected: file readable')}[state]
        self.log_indicator.setStyleSheet(f'color:{color};background:transparent;')
        self.log_indicator.setToolTip(label)
        self.game_status.setText(label)
        self.log_details.setText(f"File: {self.log or 'Not connected'}\nLast detected zone: {self.last or 'None yet'}\nLast successful read: {self.last_read or 'None yet'}")

    def find_log(self):
        if self.scanning_log: return
        self.scanning_log = True
        if not self.log: self.log_state("searching")
        saved = self.s.get('log', '')
        def scan():
            try: result = discover(saved)
            except Exception: result = ''
            self.signals.log_found.emit(result)
        threading.Thread(target=scan, daemon=True).start()

    def finish_log_scan(self, result):
        self.scanning_log = False
        if result:
            if self.log != Path(result): self.attach(result)
        elif not self.log:
            self.log_state("missing")

    def pick_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Select POE2 installation folder')
        if folder:
            for p in (Path(folder)/'logs'/'Client.txt',Path(folder)/'Client.txt'):
                if p.is_file(): self.attach(str(p)); return
            self.game_status.setText('No Client.txt in selected folder. Launch POE2 first or select the log directly.')

    def pick(self):
        filename, _ = QFileDialog.getOpenFileName(self, 'Select POE2 Client.txt', '', 'Text (*.txt);;All files (*)')
        if filename: self.attach(filename)

    def attach(self, filename):
        if not Path(filename).is_file():
            self.game_status.setText('Selected log does not exist.'); return
        self.zone_confirmed=False
        self.sync_clock()
        self.log = Path(filename)
        self.last = ""
        self.last_read = None
        self.s['log'] = str(filename)
        try:
            self.offset = max(0, self.log.stat().st_size - 1024 * 1024)
        except OSError:
            self.offset = 0
        self.pending = b''
        self.save()
        self.poll()

    def select_zone(self, zone, allow_rewind=False):
        desired = normalize_zone(zone)
        if not desired: return False
        steps = self.current_steps()
        candidates = [i for i, z in enumerate(steps) if normalize_zone(z.get('zone', '')) == desired]
        if not candidates: return False
        old = max(0, self.zone.currentIndex())
        # Route may revisit a zone. Prefer the nearest not-yet-completed upcoming step.
        upcoming = [i for i in candidates if i >= old and self.step_key(steps[i]) not in self.done]
        if upcoming: chosen = upcoming[0]
        elif old in candidates: chosen = old
        elif allow_rewind: chosen = min(candidates, key=lambda x: abs(old-x))
        else: chosen = min(candidates, key=lambda x: abs(old-x))
        self.zone.setCurrentIndex(chosen)
        return True

    def poll(self):
        if not self.log: return
        try:
            size = self.log.stat().st_size
            if size < self.offset: self.offset = 0; self.pending = b''
            with self.log.open('rb') as stream:
                stream.seek(self.offset)
                raw = stream.read(512 * 1024)
                self.offset = stream.tell()
            lines = (self.pending + raw).split(b'\n')
            self.pending = lines.pop()[-4096:]
            newest = None
            for line in lines:
                text = line.decode('utf-8', 'replace')
                area = re.search(r'''Generating level (\d+) area ["']([^"']+)["']''', text, re.I)
                if area:
                    self.endgame_area = bool(re.search(r'^(?:map|endgame|atlas)|hideout',area.group(2),re.I))
                    if self.endgame_area:self.sync_visibility()
                m = re.search(r'\[SCENE\]\s+Set Source\s+\[([^\]]+)\]', text)
                if m: newest = m.group(1).strip()
                m = re.search(r'You have entered\s+(.+?)\.?\s*$', text)
                if m:
                    newest = m.group(1).strip().rstrip('.')
                    if 'hideout' in newest.lower():self.endgame_area=True
            if newest:
                if normalize_zone(newest) != normalize_zone(self.last): self.dismissed_zone=None
                self.last = newest
                if self.follow.isChecked() and self.select_zone(newest):
                    self.game_status.setText('Detected: ' + newest)
                else:
                    self.game_status.setText('Game zone: ' + newest + ' (not in current guide or follow disabled)')
                self.log_act(newest)
                self.sync_visibility()
            self.last_read = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            self.log_state("connected")
        except OSError as exc:
            self.log = None
            self.zone_confirmed=False
            self.sync_clock()
            self.log_state("missing")
            self.find_log()

    def check_update(self, manual=False):
        if self.busy: return
        self.busy = True
        self.update_btn.setEnabled(False)
        self.update_status.setText('Checking route feeds and independent reference sources…')
        def fetch():
            try:
                candidates = []
                reports = []
                for name, url in [('Speedrun', REMOTE), ('GitHub mirror', GITHUB)]:
                    try:
                        raw = get_bytes(url)
                        guide = validate(json.loads(raw))
                        if 'steps' not in guide: raise ValueError('Not a route feed')
                        candidates.append((patch_key(patch_label(guide)), name == 'Speedrun', raw, guide))
                        reports.append(name + ': ' + patch_label(guide))
                    except Exception as exc:
                        reports.append(name + ': unavailable (' + type(exc).__name__ + ')')
                guy = discover_guy_guides()
                official = '\n'.join(reports) + '\n' + check_sources() + '\n' + '\n'.join(f'GuyThatDies Act {act}: {url}' for act,url in sorted(guy.items()))
                if not candidates: raise ValueError(official)
                _, _, raw, guide = max(candidates, key=lambda c: (c[0], c[1]))
                self.signals.finished.emit(raw, guide, official)
            except Exception as exc:
                self.signals.failed.emit(str(exc))
        threading.Thread(target=fetch, daemon=True).start()

    def _updated(self, raw, guide, official):
        self.busy = False
        self.update_btn.setEnabled(True)
        if patch_key(patch_label(guide)) < patch_key(patch_label(self.data)):
            self._failed('Older route rejected.\n' + official)
            return
        prior = self.current_zone()
        old_raw = CACHE.read_bytes() if CACHE.exists() else b''
        if hashlib.sha256(old_raw).digest() != hashlib.sha256(raw).digest():
            try:
                if CACHE.exists(): CACHE.replace(CACHE.with_suffix('.bak'))
                temp = CACHE.with_suffix('.tmp')
                temp.write_bytes(raw)
                temp.replace(CACHE)
                self.data = guide
                self.source = 'Speedrun feed / GitHub mirror'
                self.populate()
                self.select_zone(prior, allow_rewind=True)
                status = 'Route refreshed'
            except OSError as exc:
                status = 'Update downloaded but saving failed: ' + str(exc)
        else:
            status = 'Route is already current'
        self.s['checked_at'] = datetime.now(timezone.utc).isoformat(timespec='minutes')
        self.s['official_news'] = official
        self.save()
        self._set_banner()
        self.update_status.setText(self.update_status.text() + '\n' + status + ' | Checked ' + self.s['checked_at'])
        if official:
            self.update_status.setText(self.update_status.text() + '\nSource checks (availability only):\n' + official)

    def _failed(self, error):
        self.busy = False
        self.update_btn.setEnabled(True)
        self._set_banner()
        self.update_status.setText(self.update_status.text() + '\nUpdate failed (offline copy kept): ' + error)

    def open_sources(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        dialog=QDialog(self);dialog.setWindowTitle('Yogiz POE2 Overlay | Campaign references')
        layout=QVBoxLayout(dialog)
        layout.addWidget(QLabel('Preferred reference: GuyThatDies / Mobalytics'))
        links={1:GUY_GUIDES[0],2:GUY_GUIDES[1]}
        for act,url in re.findall(r'GuyThatDies Act (\d+): (https://mobalytics\.gg/poe-2/guides/[^\s]+)',self.s.get('official_news','')):
            links[int(act)]=url
        for act,url in sorted(links.items()):
            button=QPushButton(f'Act {act} | GuyThatDies');button.clicked.connect(lambda checked=False,u=url:QDesktopServices.openUrl(QUrl(u)));layout.addWidget(button)
        button=QPushButton('Structured speedrun route source');button.clicked.connect(lambda:QDesktopServices.openUrl(QUrl('https://poe2speedrun.malura.de/')));layout.addWidget(button)
        dialog.exec()

    def closeEvent(self, event):
        self.save(); self.hide(); event.ignore()
