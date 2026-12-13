import sys,json,re,threading,html,subprocess,shutil,time
from datetime import datetime
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs
from PySide6.QtCore import Qt,QUrl,QTimer,QObject,QEvent
from PySide6.QtGui import QFont,QColor,QIcon,QPixmap,QPainter,QPolygon,QPen
from PySide6.QtCore import QPoint,QSize,Signal
from PySide6.QtWidgets import *
from log_discovery import discover
from act_decoder import ActDecoder
from speedrun_guide import SpeedrunGuide
from chat_macros import Bar
from updater import Updater, VERSION
from whisper_control import create_control
from weapon_dps import create_checker
path=Path(__file__).resolve().parent/'notes.json'
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  channel=parse_qs(urlparse(self.path).query).get('channel',[''])[0]
  if not re.fullmatch(r'[A-Za-z0-9_]{1,25}',channel): self.send_error(400);return
  page=f'''<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"><style>html,body,iframe{{margin:0;width:100%;height:100%;border:0;background:#111}}</style></head><body><iframe src="https://player.twitch.tv/?channel={html.escape(channel)}&amp;parent=localhost&amp;autoplay=false" allow="autoplay; fullscreen" allowfullscreen></iframe></body></html>'''.encode()
  self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.end_headers();self.wfile.write(page)
 def log_message(self,*args): pass

TRADE_RULES="""1. Install the Chrome extension from Settings. Enable Developer mode, Load unpacked, select the supplied folder. After updates reload the extension and refresh trade tabs.
2. Paste an official POE2 trade search URL, add it, then click Open search. Sign in to Chrome and enable official Live Search. Keep each search tab open.
3. Set the maximum price and currency in the official trade search filters before enabling Live Search. The desktop shows all newly observed available listings, not the initial results.
4. Optional sound alerts announce new listings. Click Go to Hideout yourself; no automatic buying or teleporting.
5. Respect GGG trade limits and terms. No direct trade API polling; the local bridge checks Chrome every 500 ms. Do not bypass rate limits. Official live search availability and timing may vary.
6. Searches stay on this PC. No credentials are requested. Chrome communicates with the desktop over localhost only.
7. If disconnected, check Chrome, extension reload, search URL and Live Search. If a listing disappears, reopen the official search. Hideout actions may require Chrome or game focus."""
def trade_url(value):
 p=urlparse(value.strip())
 if p.scheme!='https' or p.netloc!='www.pathofexile.com' or not p.path.startswith('/trade2/search/poe2/'):return ''
 clean=p.path.rstrip('/')
 if clean.endswith('/live'):clean=clean[:-5]
 return p.scheme+'://'+p.netloc+clean
class TradeBridge(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_POST(self):
  if self.path!='/sync' or not self.headers.get('Origin','').startswith('chrome-extension://'):self.send_error(403);return
  try:
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=5000000:self.send_error(400);return
   d=json.loads(self.rfile.read(n));url=trade_url(d.get('url',''))
   with self.server.lock:
    self.server.last_contact=datetime.now().timestamp()
    if url not in self.server.allowed:self.server.last_error='Chrome contacted bridge with an unsaved search URL';self.send_error(403);return
    session=self.server.sessions.get(url,0)
    if d.get('session')!=session:
     b=json.dumps({'command':None,'session':session}).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b);return
    self.server.diagnostics[url]=(self.server.last_contact,d.get('live') is True,d.get('limited') is True,len(d.get('items',[])),d.get('stats',{}))
    self.server.last_error=''
    if d.get('limited') is True:
     self.server.limited.add(url);self.server.data[url]=(datetime.now().timestamp(),[]);self.server.commands.pop(url,None)
    elif d.get('live') is True:
     self.server.limited.discard(url)
     previous=self.server.data.get(url,(0,[]))[1];incoming=d.get('items',[])
     if incoming or not previous or self.server.sources.get(url)==d.get('source'):
      self.server.data[url]=(datetime.now().timestamp(),incoming);self.server.sources[url]=d.get('source')
    elif url not in self.server.data:self.server.data[url]=(datetime.now().timestamp(),[])
    command=None
    pending=self.server.commands.get(url)
    if pending:
     if datetime.now().timestamp()-pending[1]>10:self.server.commands.pop(url,None)
     elif any(isinstance(item,dict) and item.get('id')==pending[0] for item in d.get('items',[])):
      command=pending[0];self.server.commands.pop(url,None)
   b=json.dumps({'command':command,'session':self.server.sessions.get(url,0)}).encode()
   self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b)
  except Exception:
   with self.server.lock:self.server.last_error='Invalid bridge request or response'
   self.send_error(400)
class TradeResizeHandle(QLabel):
 def __init__(self,window,auto):
  super().__init__('↘',window);self.target=window;self.auto=auto;self.start=None;self.setFixedSize(28,28);self.setAlignment(Qt.AlignCenter);self.setStyleSheet('background:#383838;color:white;font-size:18px;');self.setCursor(Qt.SizeFDiagCursor)
 def mousePressEvent(self,event):
  if event.button()==Qt.LeftButton:self.auto.setChecked(False);self.start=(event.globalPosition().toPoint(),self.target.size());event.accept()
 def mouseMoveEvent(self,event):
  if self.start and event.buttons() & Qt.LeftButton:
   delta=event.globalPosition().toPoint()-self.start[0];self.target.resize(max(280,self.start[1].width()+delta.x()),max(130,self.start[1].height()+delta.y()));event.accept()
 def mouseReleaseEvent(self,event):self.start=None;event.accept()

class TradeAlertsWindow(QWidget):
 def game_screen(self):
  if sys.platform!='win32':return None
  import ctypes
  from ctypes import wintypes
  user=ctypes.windll.user32;matches=[]
  @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
  def visit(hwnd,param):
   if user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd):
    title=ctypes.create_unicode_buffer(512);user.GetWindowTextW(hwnd,title,512)
    if title.value.strip().lower() in ('path of exile 2','path of exile'):
     rect=wintypes.RECT()
     if user.GetWindowRect(hwnd,ctypes.byref(rect)):matches.append((rect.left,rect.top,rect.right,rect.bottom))
   return True
  user.EnumWindows(visit,0)
  if not matches:return None
  # Match Windows monitor device name to Qt screen, avoiding DPI coordinate mismatches.
  class MonitorInfo(ctypes.Structure):
   _fields_=[('cbSize',wintypes.DWORD),('rcMonitor',wintypes.RECT),('rcWork',wintypes.RECT),('dwFlags',wintypes.DWORD),('szDevice',wintypes.WCHAR*32)]
  rect=wintypes.RECT(*matches[0]);user.MonitorFromRect.argtypes=[ctypes.POINTER(wintypes.RECT),wintypes.DWORD];user.MonitorFromRect.restype=wintypes.HANDLE
  monitor=user.MonitorFromRect(ctypes.byref(rect),2);info=MonitorInfo();info.cbSize=ctypes.sizeof(info)
  user.GetMonitorInfoW.argtypes=[wintypes.HANDLE,ctypes.c_void_p]
  if user.GetMonitorInfoW(monitor,ctypes.byref(info)):
   return next((s for s in QApplication.screens() if s.name().lower()==info.szDevice.lower()),None)
  return None
 def anchor_to_game(self):
  screen=self.game_screen()
  if screen is None:return
  area=screen.availableGeometry()
  if getattr(self,'game_monitor',None)!=screen.name() or not area.contains(self.frameGeometry()):
   self.move(max(area.left(),area.right()-self.width()-24),area.top()+80);self.game_monitor=screen.name()

 def resizeEvent(self,event):
  super().resizeEvent(event)
  if hasattr(self,'grip'):self.grip.move(self.width()-32,self.height()-32);self.grip.raise_()
 def showEvent(self,event):
  super().showEvent(event)
  self.anchor_to_game()
  if hasattr(self,'grip'):self.grip.show();self.grip.move(self.width()-32,self.height()-32);self.grip.raise_()

class TradeTitleBar(QWidget):
 def __init__(self,window,title):
  super().__init__(window);self.target=window;self.offset=None
  layout=QHBoxLayout(self);layout.setContentsMargins(4,2,4,2)
  label=QLabel(title);label.setAttribute(Qt.WA_TransparentForMouseEvents);layout.addWidget(label,1)
  close=QPushButton('×');close.setFixedWidth(26);close.clicked.connect(window.hide);layout.addWidget(close)
  self.setStyleSheet('TradeTitleBar {background:transparent;} QLabel {color:white;font-weight:bold;}')
  self.setCursor(Qt.SizeAllCursor)
 def mousePressEvent(self,event):
  if event.button()==Qt.LeftButton:self.offset=event.globalPosition().toPoint()-self.target.frameGeometry().topLeft();event.accept()
 def mouseMoveEvent(self,event):
  if self.offset is not None and event.buttons() & Qt.LeftButton:self.target.move(event.globalPosition().toPoint()-self.offset);event.accept()
 def mouseReleaseEvent(self,event):
  self.offset=None;event.accept()

class BundledPriceChecker(QWidget):
 def __init__(self,owner):
  super().__init__(None,Qt.Window|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
  self.owner=owner;self.process=None;self.stopping=False;self.last_error='';self.menu_request=None;self.menu_deadline=0;self.resize(520,440)
  self.setWindowTitle('Yogiz POE2 Overlay | Price Checker')
  self.setProperty('opaqueInteractive',True)
  self.setAttribute(Qt.WA_TranslucentBackground,False);self.setAttribute(Qt.WA_TransparentForMouseEvents,False);self.setAutoFillBackground(True)
  self.setStyleSheet('QWidget {background:#202020;color:white;} QLabel {background:transparent;} QPushButton {background:#383838;color:white;padding:8px;border:1px solid #666;border-radius:4px;} QPushButton:hover {background:#505050;} QPushButton:disabled {background:#252525;color:#777;border-color:#333;} QPushButton:checked {background:#345b45;}')
  layout=QVBoxLayout(self);layout.addWidget(TradeTitleBar(self,'Yogiz POE2 Overlay | Price Checker'))
  self.preferences=QLabel();self.preferences.setTextFormat(Qt.PlainText);self.preferences.setWordWrap(True);layout.addWidget(self.preferences)
  self.instructions=QLabel();self.instructions.setTextFormat(Qt.PlainText);self.instructions.setWordWrap(True);layout.addWidget(self.instructions)
  self.refresh_preferences()
  self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
  self.launch_button=QPushButton('Start Price Checker');self.launch_button.clicked.connect(self.launch);layout.addWidget(self.launch_button)
  self.stop_button=QPushButton('Stop Price Checker');self.stop_button.clicked.connect(self.stop);layout.addWidget(self.stop_button)
  self.menu_button=QPushButton('Open Price Checker Settings');self.menu_button.clicked.connect(self.open_menu);layout.addWidget(self.menu_button)
  self.auto_button=QPushButton();self.auto_button.setCheckable(True);self.auto_button.setChecked(bool(owner.s.get('bundled_price_autostart',True)));self.auto_button.toggled.connect(self.set_autostart);self.update_auto_label();layout.addWidget(self.auto_button)
  note=QLabel('Built-in pricing component based on Exiled Exchange 2 (MIT). Runtime: '+self.executable.parent.name+'. No separate installation required.');note.setWordWrap(True);layout.addWidget(note)
  self.timer=QTimer(self);self.timer.timeout.connect(self.refresh_status);self.timer.start(250);self.refresh_status()
  self.preference_timer=QTimer(self);self.preference_timer.timeout.connect(self.refresh_preferences);self.preference_timer.start(1000)
 def refresh_preferences(self):
  config_path=path.parent/'price-engine-settings'/'apt-data'/'config.json'
  normal,locked,overlay,league='Ctrl + D (default)','Ctrl + Alt + D (default)','Shift + Space','Not yet selected'
  try:
   config=json.loads(config_path.read_text(encoding='utf-8-sig'))
   widget=next(w for w in config['widgets'] if w.get('wmType')=='price-check')
   normal=' + '.join(str(v) for v in (widget.get('hotkeyHold'),widget.get('hotkey')) if v) if widget.get('hotkey') else 'Disabled'
   locked=widget.get('hotkeyLocked') or 'Disabled'
   overlay=config.get('overlayKey') or 'Shift + Space'
   league=config.get('leagueId') or 'Not yet selected'
  except FileNotFoundError:pass
  except (OSError,ValueError,KeyError,TypeError,AttributeError,StopIteration):
   normal=locked=league='Settings not readable yet'
  self.preferences.setText('Saved Price Check shortcut: '+str(normal)+'\nSaved persistent shortcut: '+str(locked)+'\nSaved trade league: '+str(league))
  self.instructions.setText('Change shortcuts or league: Click Open Price Checker Settings. You can also press '+str(overlay)+' in POE2 and click the gear icon. Choose Hotkeys to change either Price Check shortcut, or Price Check to select your league (Refresh loads available leagues). Click Save. You can also click the league name in the price results window to open its settings.')
 @property
 def executable(self):
  try:
   pin=json.loads((path.parent/'price-engine-pin.json').read_text(encoding='utf-8-sig'))
   tag,commit=pin['tag'],pin['commit']
   if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+',tag) or not re.fullmatch(r'[a-f0-9]{40}',commit):raise ValueError('Invalid pricing manifest')
   return path.parent/('price-engine-'+tag+'-'+commit[:8]+'-y3')/'Yogiz POE2 Overlay Price Checker.exe'
  except (OSError,ValueError,KeyError,TypeError):
   return path.parent/'price-engine-v0.16.3-y3'/'Yogiz POE2 Overlay Price Checker.exe'
 def running(self):
  return self.process is not None and self.process.poll() is None
 def refresh_status(self):
  running=self.running()
  if self.menu_deadline:
   import time
   ack=self.menu_request.with_suffix('.ack') if self.menu_request else None
   if ack and ack.is_file():
    try:
     result=ack.read_text(encoding='utf-8').strip()
     ack.unlink()
    except OSError:result='error'
    self.menu_deadline=0
    if result=='accepted':self.hide()
    else:
     self.last_error='Pricing settings failed to open. Restart Price Checker and try again.'
     self.show();self.raise_();self.activateWindow()
   elif not running or time.monotonic()>=self.menu_deadline:
    self.cancel_menu()
    self.last_error='Pricing settings did not respond. Stop and start Price Checker, then try again.'
    self.show();self.raise_();self.activateWindow()
  if not running and self.menu_request:
   shutil.rmtree(self.menu_request.parent,ignore_errors=True);self.menu_request=None
  self.menu_button.setEnabled(not self.menu_deadline and not self.stopping and self.executable.is_file() and self.owner.feature('price'))
  if self.stopping and not running:self.stopping=False
  self.launch_button.setEnabled(not running and self.executable.is_file() and self.owner.feature('price'))
  self.stop_button.setEnabled(running and not self.stopping)
  if self.last_error:self.status.setText(self.last_error)
  elif self.menu_deadline:self.status.setText('Opening Price Checker Settings...')
  elif self.stopping:self.status.setText('Stopping Price Checker...')
  elif running:self.status.setText('Price Checker running. Return to POE2 and use your saved shortcut.')
  elif not self.executable.is_file():self.status.setText('Bundled pricing files are missing. Reinstall Yogiz POE2 Overlay.')
  else:self.status.setText('Price Checker stopped. Click Start to enable your shortcuts.')
 def launch(self):
  import os,tempfile
  if self.running() or not self.owner.feature('price'):return
  self.last_error=''
  if not self.executable.is_file():self.refresh_status();return
  try:
   data=path.parent/'price-engine-settings';data.mkdir(parents=True,exist_ok=True)
   if self.menu_request:shutil.rmtree(self.menu_request.parent,ignore_errors=True)
   self.menu_request=Path(tempfile.mkdtemp(prefix='YogizPriceMenu-'))/'request'
   env=os.environ.copy();env.update(YOGIZ_PRICE_DATA=str(data),YOGIZ_PRICE_PARENT=str(os.getpid()),YOGIZ_PRICE_MENU_REQUEST=str(self.menu_request))
   self.process=subprocess.Popen([str(self.executable),'--no-updates'],cwd=str(self.executable.parent),env=env)
  except OSError as exc:self.last_error='Could not start Price Checker: '+str(exc)
  self.refresh_status()
 def cancel_menu(self):
  self.menu_deadline=0
  if self.menu_request:
   for p in (self.menu_request,self.menu_request.with_suffix('.ack')):
    try:p.unlink(missing_ok=True)
    except OSError:pass
 def open_menu(self):
  import time
  if not self.owner.feature('price') or self.stopping or self.menu_deadline:return
  if not self.running():self.launch()
  if not self.running() or not self.menu_request:
   self.show();self.raise_();self.refresh_status();return
  try:
   self.cancel_menu()
   self.last_error=''
   self.menu_request.write_text('open',encoding='utf-8')
   self.menu_deadline=time.monotonic()+30
   self.show();self.raise_()
  except OSError as exc:
   self.last_error='Could not request pricing settings: '+str(exc)
   self.show();self.raise_()
  self.refresh_status()
 def stop(self):
  self.cancel_menu()
  self.last_error=''
  if self.running():
   self.stopping=True
   try:self.process.terminate()
   except OSError as exc:self.stopping=False;self.last_error='Could not stop Price Checker: '+str(exc)
  self.refresh_status()
 def update_auto_label(self):
  self.auto_button.setText('Start with Yogiz POE2 Overlay: '+('Enabled' if self.auto_button.isChecked() else 'Disabled'))
 def set_autostart(self,enabled):
  self.owner.s['bundled_price_autostart']=bool(enabled);self.owner.save();self.update_auto_label()


class TradeWindow(QWidget):
 def __init__(self,parent):
  super().__init__(None,Qt.Window|Qt.WindowStaysOnTopHint|Qt.FramelessWindowHint);self.setAttribute(Qt.WA_TranslucentBackground,True);self.parent_overlay=parent;self.setWindowTitle('Yogiz POE2 Overlay | Trade Settings');self.resize(540,400)
  self.setStyleSheet('QWidget{background:transparent;color:white} QPushButton,QLineEdit,QComboBox{background:#383838;color:white;padding:5px} QComboBox QAbstractItemView{background:#303030;color:white}')
  self.file=path.parent/'trade_searches.json';self.searches=[];self.names={};self.seen=set();self.last_view=None;self.bridge=None
  try:
   saved=json.loads(self.file.read_text());entries=saved if isinstance(saved,list) else []
   for entry in entries:
    u=trade_url(entry if isinstance(entry,str) else entry.get('url',''))
    if u and u not in self.searches:self.searches.append(u);self.names[u]=entry.get('name','') if isinstance(entry,dict) else ''
  except Exception:pass
  try:
   self.bridge=ThreadingHTTPServer(('127.0.0.1',28743),TradeBridge);self.bridge.lock=threading.Lock();self.bridge.allowed=set(self.searches);self.bridge.data={};self.bridge.limited=set();self.bridge.diagnostics={};self.bridge.sessions={};self.bridge.sources={};self.bridge.last_contact=0;self.bridge.last_error='';self.bridge.commands={};threading.Thread(target=self.bridge.serve_forever,daemon=True).start()
  except OSError:pass
  layout=QVBoxLayout(self);layout.addWidget(TradeTitleBar(self,'Yogiz POE2 Overlay | Trade Settings'));self.name_input=QLineEdit();self.name_input.setPlaceholderText('Search name (optional)');layout.addWidget(self.name_input);line=QHBoxLayout();self.url=QLineEdit();self.url.setPlaceholderText('Paste official POE2 trade search URL');line.addWidget(self.url,1);add=QPushButton('Add');add.clicked.connect(self.add);line.addWidget(add);layout.addLayout(line)
  line=QHBoxLayout();self.choice=QComboBox();self.choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon);self.choice.setMinimumContentsLength(20);line.addWidget(self.choice,1)
  for label,fn in [('Open search',self.open_search),('Remove',self.remove),('Setup & Rules',self.rules)]:
   b=QPushButton(label);b.clicked.connect(fn);line.addWidget(b)
  layout.addLayout(line);self.sound=QCheckBox('Sound alerts');layout.addWidget(self.sound);self.popup=QCheckBox('Show window on new listing');self.popup.setChecked(True);layout.addWidget(self.popup);self.setAttribute(Qt.WA_ShowWithoutActivating,True);self.status=QLabel();layout.addWidget(self.status);diag_button=QPushButton('Trade Diagnostics');diag_button.clicked.connect(self.show_diagnostics);layout.addWidget(diag_button)
  self.alert=TradeAlertsWindow(None,Qt.Tool|Qt.WindowStaysOnTopHint|Qt.FramelessWindowHint);self.alert.setAttribute(Qt.WA_TranslucentBackground,True);self.alert.setWindowTitle('Yogiz POE2 Overlay | Trade Alerts');self.alert.setAttribute(Qt.WA_ShowWithoutActivating,True);self.alert.resize(300,340);self.alert.setMinimumSize(280,180);self.alert.setStyleSheet(self.styleSheet());alert_layout=QVBoxLayout(self.alert);alert_layout.addWidget(TradeTitleBar(self.alert,'Yogiz POE2 Overlay | Trade Alerts'))
  show_alert=QPushButton('Show trade alerts');show_alert.clicked.connect(self.alert.show);layout.addWidget(show_alert)
  scroll=QScrollArea();self.alert_scroll=scroll;scroll.setWidgetResizable(True);self.results=QWidget();self.rows=QVBoxLayout(self.results);self.alert_cards={};scroll.setWidget(self.results);alert_layout.addWidget(scroll,1);grip_line=QHBoxLayout();self.auto_size=QCheckBox('Auto size');self.auto_size.setChecked(True);grip_line.addWidget(self.auto_size);grip_line.addStretch();grip_line.addSpacing(36);self.alert.grip=TradeResizeHandle(self.alert,self.auto_size);self.alert.grip.setStyleSheet('QLabel {background:#555;color:white;border:1px solid white;font-size:22px;}');self.alert.grip.show();self.alert.grip.raise_();self.auto_size.toggled.connect(lambda enabled:self.fit_alert() if enabled else None);alert_layout.addLayout(grip_line)
  self.refresh_choices();self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(100);self.monitor_timer=QTimer(self);self.monitor_timer.timeout.connect(lambda:self.alert.anchor_to_game() if self.alert.isVisible() else None);self.monitor_timer.start(1000)
 def show_diagnostics(self):
  if not self.bridge:message='Local bridge failed to start (port 28743).'
  else:
   with self.bridge.lock:contact=self.bridge.last_contact;error=self.bridge.last_error;details=dict(self.bridge.diagnostics);accepted={u:len(v[1]) for u,v in self.bridge.data.items()}
   now=datetime.now().timestamp();lines=['Local bridge: running on port 28743','Last Chrome contact: '+(f'{max(0,int(now-contact))} seconds ago' if contact else 'Never'),'Last bridge error: '+(error or 'None')]
   for i,u in enumerate(self.searches):
    info=details.get(u);name=self.names.get(u) or f'Search {i+1}'
    lines.append(name+': '+(f'{max(0,int(now-info[0]))}s ago | Live: {info[1]} | Rate limited: {info[2]} | Sent: {info[3]} | Accepted: {accepted.get(u,0)}\n    Rows: {info[4].get('rows','?')} | Buttons: {info[4].get('buttons','?')} | Prices: {info[4].get('prices','?')}' if info else 'No matching Chrome messages'))
   lines.append('Latest display delay: '+str(getattr(self,'last_alert_latency','Not measured'))+' ms');message='\n'.join(lines)
  QMessageBox.information(self,'Yogiz POE2 Overlay | Trade Diagnostics',message)
 def rules(self):QMessageBox.information(self,'Yogiz POE2 Overlay | Trade Setup & Rules',TRADE_RULES)
 def refresh_choices(self):
  self.choice.clear()
  for i,u in enumerate(self.searches):self.choice.addItem(self.names.get(u) or f'Search {i+1}',u)
  if self.bridge:
   with self.bridge.lock:self.bridge.allowed=set(self.searches)
 def save(self):
  self.file.write_text(json.dumps([{'url':u,'name':self.names.get(u,'')} for u in self.searches]),encoding='utf-8');self.refresh_choices()
 def add(self):
  u=trade_url(self.url.text())
  if not u:QMessageBox.warning(self,'Yogiz POE2 Overlay','Paste an official POE2 trade search URL.');return
  self.reset_search(u)
  if u not in self.searches:self.searches.append(u)
  if self.name_input.text().strip():self.names[u]=self.name_input.text().strip()
  self.save();self.refresh();self.choice.setCurrentIndex(self.choice.findData(u));self.url.clear();self.name_input.clear()
 def reset_search(self,u):
  self.seen={key for key in self.seen if key[0]!=u};self.last_view=None
  if self.bridge:
   with self.bridge.lock:
    self.bridge.data.pop(u,None);self.bridge.sources.pop(u,None);self.bridge.commands.pop(u,None);self.bridge.diagnostics.pop(u,None);self.bridge.limited.discard(u);self.bridge.sessions[u]=self.bridge.sessions.get(u,0)+1
 def remove(self):
  u=self.choice.currentData()
  if u in self.searches:self.searches.remove(u);self.reset_search(u);self.names.pop(u,None);self.save();self.refresh()
 def open_search(self):
  import webbrowser
  u=self.choice.currentData()
  if u:
   if self.bridge:
    with self.bridge.lock:
     for item in self.bridge.data.get(u,(0,[]))[1]:
      if isinstance(item,dict) and 'id' in item:self.seen.add((u,item['id']))
     self.bridge.data.pop(u,None);self.bridge.commands.pop(u,None)
   self.alert.hide();webbrowser.open(u)
 def go(self,u,i):
  if self.bridge:
   with self.bridge.lock:self.bridge.commands[u]=(i,datetime.now().timestamp())
 def refresh(self):
  if not self.bridge:self.status.setText('Local trade bridge unavailable: port 28743 is busy.');return
  with self.bridge.lock:data=dict(self.bridge.data);limited=set(self.bridge.limited)
  now=datetime.now().timestamp();view=[]
  for u in self.searches:
   stamp,items=data.get(u,(0,[]));connected=now-stamp<90 and u not in limited
   view.append((u,connected,sorted((item for item in items if isinstance(item,dict) and isinstance(item.get('time'),(int,float)) and now-item['time']/1000<45),key=lambda item:item.get('position',0)) if connected else []))
  self.status.setText(f'{sum(v[1] for v in view)}/{len(view)} searches connected\n'+'\n'.join((self.names.get(u) or f'Search {i+1}')+(': Rate limited by trade website' if u in limited else ': Connected' if connected else ': Waiting for Chrome') for i,(u,connected,_) in enumerate(view)))
  if (view,limited)==self.last_view:return
  self.last_view=(view,limited)
  queues=[(u,list(items)) for u,connected,items in view if items]
  newest=[]
  while queues:
   j=max(range(len(queues)),key=lambda j:queues[j][1][0].get('time',0))
   u,items=queues[j];newest.append((u,items.pop(0)))
   if not items:queues.pop(j)
  active={(u,item['id']) for u,item in newest if 'id' in item}
  for key in list(self.alert_cards):
   if key not in active:
    card,*_=self.alert_cards.pop(key);self.rows.removeWidget(card);card.hide();card.deleteLater()
  while self.rows.count():
   entry=self.rows.takeAt(0)
   if entry.widget() and entry.widget() not in [v[0] for v in self.alert_cards.values()]:entry.widget().hide();entry.widget().deleteLater()
  new_arrival=False
  for u,item in newest:
   if not isinstance(item,dict) or not all(k in item for k in ('id','price','currency')):continue
   key=(u,item['id'])
   if key not in self.seen:
    new_arrival=True;self.seen.add(key)
    if self.sound.isChecked():QApplication.beep()
    if self.popup.isChecked():
     if self.alert.isMinimized():self.alert.setWindowState(self.alert.windowState() & ~Qt.WindowMinimized)
     self.alert.show();self.alert.raise_()
   if key not in self.alert_cards:
    card=QWidget();cl=QVBoxLayout(card);cl.setContentsMargins(0,0,0,0);title=QLabel();title.setTextFormat(Qt.PlainText);cl.addWidget(title);name=QLabel();name.setTextFormat(Qt.PlainText);name.setWordWrap(True);cl.addWidget(name);b=QPushButton();b.clicked.connect(lambda checked=False,u=u,i=item['id']:self.go(u,i));cl.addWidget(b);self.alert_cards[key]=(card,title,name,b)
   card,title,name,b=self.alert_cards[key];title.setText('Search '+(self.names.get(u) or str(self.searches.index(u)+1)))
   name.setText(str((item.get('name') if item.get('name') not in (None,'','Item name unavailable','Unknown item') else self.names.get(u)) or 'Item name unavailable'))
   b.setText(str(item['price'])+' '+str(item['currency'])+' | Go to Hideout');self.rows.addWidget(card)
  if not any(items for _,_,items in view):self.rows.addWidget(QLabel('Waiting for new available listings…'))
  self.rows.addStretch()
  self.alert.grip.raise_()
  if new_arrival:
   self.last_alert_latency=max(0,int(now*1000-max(item.get('time',0) for _,item in newest)))
   QTimer.singleShot(0,lambda:self.alert_scroll.verticalScrollBar().setValue(0))
  QTimer.singleShot(0,self.fit_alert)
 def fit_alert(self):
  if not self.auto_size.isChecked():return
  self.rows.invalidate();self.rows.activate()
  height=sum(self.rows.itemAt(i).widget().sizeHint().height() for i in range(self.rows.count()) if self.rows.itemAt(i).widget())+max(0,self.rows.count()-1)*max(6,self.rows.spacing())+110
  screen=self.alert.screen();limit=int(screen.availableGeometry().height()*0.85) if screen else 750
  self.alert.resize(self.alert.width(),min(limit,max(200,height)))


class MapTimer(QWidget):
 def __init__(self,guide):
  super().__init__(None,Qt.Tool|Qt.WindowStaysOnTopHint|Qt.FramelessWindowHint)
  self.setAttribute(Qt.WA_TranslucentBackground);self.setWindowTitle('Yogiz POE2 Overlay | Map Timer');self.resize(320,350)
  self.guide=guide;self.log=None;self.offset=0;self.partial=b'';self.active_run=None;self.entered=None;self.pending_area=None;self.history=[];self.finished=None
  self.file=path.parent/'map_history.json'
  try:self.history=json.loads(self.file.read_text())[-10:]
  except Exception:pass
  self.setStyleSheet('QWidget{background:transparent;color:white} QPushButton{background:#383838;color:white;padding:5px}')
  layout=QVBoxLayout(self);layout.addWidget(TradeTitleBar(self,'Yogiz POE2 Overlay | Map Timer'))
  self.zone=QLabel('Waiting for a new map');layout.addWidget(self.zone);self.clock=QLabel('00:00');self.clock.setFont(QFont('Segoe UI',26));layout.addWidget(self.clock)
  self.average=QLabel();layout.addWidget(self.average);self.recent=QLabel();self.recent.setTextFormat(Qt.PlainText);layout.addWidget(self.recent)
  done=QPushButton('Mark map complete');done.clicked.connect(lambda:self.finish('Completed'));layout.addWidget(done)
  pick=QPushButton('Select game log');pick.clicked.connect(guide.pick);layout.addWidget(pick)
  self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(250);self.refresh_timer()
 def duration(self):
  return self.active_run['seconds']+(max(0,datetime.now().timestamp()-self.entered) if self.entered is not None else 0) if self.active_run else 0
 def pause(self,stamp):
  if self.active_run and self.entered is not None:self.active_run['seconds']+=max(0,stamp-self.entered);self.entered=None
 def finish(self,status,stamp=None):
  if not self.active_run:return
  self.pause(stamp if stamp is not None else datetime.now().timestamp());self.active_run['status']=status;self.finished=self.active_run['key'];self.history.append(self.active_run);self.history=self.history[-10:];self.active_run=None
  try:self.file.write_text(json.dumps(self.history),encoding='utf-8')
  except OSError:pass
  self.refresh_timer()
 def parse_log_line(self,line):
  m=re.match(r'(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})',line)
  try:stamp=datetime.strptime(m.group(1),'%Y/%m/%d %H:%M:%S').timestamp() if m else datetime.now().timestamp()
  except ValueError:stamp=datetime.now().timestamp()
  gen=re.search(r'''Generating level (\d+) area ["']([^"']+)["'] with seed (\d+)''',line,re.I)
  if gen:
   self.pause(stamp);self.pending_area=(int(gen.group(1)),gen.group(2),gen.group(3));return
  if re.search(r'\b(?:map (?:is )?complete(?:d)?|map completion achieved)\b',line,re.I) and '[INFO Client' in line and ' : ' not in line:
   self.finish('Completed',stamp);return
  if re.search(r'abnormal disconnect|disconnected from server|returning to login screen',line,re.I):self.pause(stamp);self.pending_area=None;return
  enter=re.search(r'You have entered\s+(.+?)\.?\s*$',line)
  scene=re.search(r'\[SCENE\]\s+Set Source\s+\[([^\]]+)\]',line)
  if not (enter or scene):return
  name=(enter or scene).group(1).strip().rstrip('.')
  if not self.pending_area:
   if enter and self.active_run and self.entered is not None:self.active_run['name']=name
   return
  level,area,seed=self.pending_area;self.pending_area=None;key=area+':'+seed
  is_map=bool(re.search(r'^(?:map|endgame_map|atlas_map)',area,re.I)) and not re.search(r'hideout|town|hub',area,re.I)
  if not is_map:self.pause(stamp);return
  if key==self.finished:return
  if self.active_run and self.active_run['key']!=key:self.finish('Left / next map',stamp)
  if not self.active_run:self.active_run={'key':key,'name':name,'level':level,'seconds':0}
  if self.entered is None:self.entered=stamp
 def poll(self):
  log=self.guide.log
  if log!=self.log:
   self.pause(datetime.now().timestamp());self.log=log;self.pending_area=None;self.partial=b''
   try:self.offset=log.stat().st_size if log else 0
   except OSError:self.offset=0
  if self.log:
   try:
    if self.log.stat().st_size<self.offset:self.pause(datetime.now().timestamp());self.offset=0;self.partial=b'';self.pending_area=None
    with self.log.open('rb') as f:f.seek(self.offset);raw=f.read(512*1024);self.offset=f.tell()
    lines=(self.partial+raw).split(b'\n');self.partial=lines.pop()
    for line in lines:self.parse_log_line(line.decode('utf-8','replace'))
   except OSError:self.pause(datetime.now().timestamp())
  self.refresh_timer()
 def refresh_timer(self):
  def fmt(s):return f'{int(s)//60:02d}:{int(s)%60:02d}'
  self.zone.setText((self.active_run['name']+(' | Running' if self.entered is not None else ' | Paused')) if self.active_run else ('Waiting for a new map' if self.log else 'Waiting for game log'))
  self.clock.setText(fmt(self.duration()))
  avg=sum(x['seconds'] for x in self.history)/len(self.history) if self.history else 0
  self.average.setText('Average (last '+str(len(self.history))+'): '+fmt(avg)+' | Maps/h: '+(f'{3600/avg:.1f}' if avg else '0'))
  self.recent.setText('\n'.join(f"{x['name']}  {fmt(x['seconds'])}  {x['status']}" for x in reversed(self.history)) or 'No finished maps yet')


class TwitchControls(QWidget):
 def __init__(self,owner):
  super().__init__(None,Qt.Window|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
  self.owner=owner;self.player=None;self.applied_opacity=None
  self.setWindowTitle('Yogiz POE2 Overlay | Twitch Controls')
  self.setAttribute(Qt.WA_TranslucentBackground,True)
  self.setStyleSheet('QWidget {color:white;} QLabel {background:transparent;color:white;} QLineEdit {background:#303030;color:white;border:1px solid #666;padding:6px;} QPushButton {background:#383838;color:white;border:1px solid #555;padding:6px;} QPushButton:hover {background:#505050;} QPushButton:disabled {color:#888;}')
  layout=QVBoxLayout(self);layout.addWidget(TradeTitleBar(self,'Yogiz POE2 Overlay | Twitch'))
  self.channel=QLineEdit(str(owner.s.get('channel','')));self.channel.setPlaceholderText('Twitch channel or URL');layout.addWidget(self.channel)
  row=QHBoxLayout();watch=QPushButton('Watch');watch.clicked.connect(self.watch);row.addWidget(watch);self.stop_button=QPushButton('Stop Player');self.stop_button.clicked.connect(self.stop_player);row.addWidget(self.stop_button);layout.addLayout(row)
  try:opacity=max(10,min(100,int(owner.s.get('twitch_opacity',100))))
  except (TypeError,ValueError):opacity=100
  row=QHBoxLayout();row.addWidget(QLabel('Twitch Opacity'))
  self.opacity=QSlider(Qt.Horizontal);self.opacity.setRange(10,100);self.opacity.setValue(opacity);self.opacity.setToolTip('100% is fully visible. Lower values make the player more transparent.');row.addWidget(self.opacity,1)
  self.opacity_label=QLabel(str(opacity)+'%');self.opacity_label.setMinimumWidth(36);row.addWidget(self.opacity_label);layout.addLayout(row)
  self.opacity.valueChanged.connect(self.change_opacity)
  self.opacity_save=QTimer(self);self.opacity_save.setSingleShot(True);self.opacity_save.setInterval(400);self.opacity_save.timeout.connect(owner.save)
  self.status=QLabel('Choose a channel and click Watch. Notes remain available.');self.status.setWordWrap(True);layout.addWidget(self.status)
  self.channel.returnPressed.connect(self.watch)
  self.resize(390,190)
  self.stop_button.setEnabled(False)
  self.timer=QTimer(self);self.timer.timeout.connect(self.check_player);self.timer.start(500)
 def toggle(self):
  if self.isVisible():self.hide();return
  if not self.owner.feature('twitch'):return
  if not getattr(self,'positioned',False):
   try:
    x=int(self.owner.s.get('twitch_x',self.owner.x()+self.owner.width()+12));y=int(self.owner.s.get('twitch_y',self.owner.y()))
   except (TypeError,ValueError):x=self.owner.x();y=self.owner.y()
   screen=QApplication.screenAt(QPoint(x,y)) or self.owner.screen()
   if screen:
    bounds=screen.availableGeometry();x=max(bounds.left(),min(x,bounds.right()-self.width()+1));y=max(bounds.top(),min(y,bounds.bottom()-self.height()+1))
   self.move(x,y);self.positioned=True
  self.show();self.raise_();self.activateWindow()
 def remember_position(self):
  if getattr(self,'positioned',False):
   self.owner.s.update(twitch_x=self.x(),twitch_y=self.y())
 def hideEvent(self,event):
  self.remember_position()
  super().hideEvent(event)
 def watch(self):
  if not self.owner.feature('twitch'):return
  raw=self.channel.text().strip()
  try:
   parsed=urlparse(raw if '://' in raw else 'https://'+raw) if '/' in raw else None
   if parsed and parsed.hostname not in ('twitch.tv','www.twitch.tv','m.twitch.tv'):
    raise ValueError('Enter a Twitch channel name or Twitch URL.')
   name=parsed.path.strip('/').split('/')[0] if parsed else raw
   if not re.fullmatch(r'[A-Za-z0-9_]{1,25}',name):raise ValueError('Enter a Twitch channel name or Twitch URL.')
  except ValueError as exc:
   self.status.setText(str(exc));return
  self.stop_player()
  self.owner.s['channel']=name;self.channel.setText(name);self.remember_position();self.owner.save()
  x,y=self.x(),self.y()+self.height()+8
  screen=self.screen()
  width,height=480,320
  if screen:
   bounds=screen.availableGeometry();width=min(width,bounds.width());height=min(height,bounds.height());x=max(bounds.left(),min(x,bounds.right()-width+1));y=max(bounds.top(),min(y,bounds.bottom()-height+1))
  try:
   self.player=subprocess.Popen([sys.executable,str(path.parent/'twitch_player_v11.pyw'),f'http://localhost:{server.server_port}/?channel={name}',str(x),str(y),str(width),str(height)])
   self.status.setText('Player launched. You can hide these controls and keep using Notes.')
   self.stop_button.setEnabled(True)
  except OSError as exc:
   self.status.setText('Could not open Twitch player: '+str(exc))
 def change_opacity(self,value):
  self.opacity_label.setText(str(value)+'%')
  self.owner.s['twitch_opacity']=value
  self.applied_opacity=None
  self.apply_player_opacity()
  self.opacity_save.start()
 def apply_player_opacity(self):
  if sys.platform!='win32' or self.player is None or self.player.poll() is not None:return
  import ctypes
  from ctypes import wintypes
  user=ctypes.WinDLL('user32',use_last_error=True)
  user.FindWindowW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR];user.FindWindowW.restype=wintypes.HWND
  user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)];user.GetWindowThreadProcessId.restype=wintypes.DWORD
  # Match the actual player process rather than the first window with this title.
  matches=[]
  callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
  user.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
  user.IsWindowVisible.argtypes=[wintypes.HWND]
  def inspect(hwnd,_):
   pid=wintypes.DWORD();user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
   if pid.value==self.player.pid and user.IsWindowVisible(hwnd):
    title=ctypes.create_unicode_buffer(512);user.GetWindowTextW(hwnd,title,512)
    if title.value.startswith('Yogiz POE2 Overlay | Twitch'):matches.append(hwnd)
   return True
  callback=callback_type(inspect)
  user.EnumWindows.argtypes=[callback_type,wintypes.LPARAM]
  user.EnumWindows(callback,0)
  if not matches:return
  hwnd=matches[0]
  value=self.opacity.value()
  user.GetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int];user.GetWindowLongW.restype=ctypes.c_long
  user.SetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int,ctypes.c_long];user.SetWindowLongW.restype=ctypes.c_long
  user.SetLayeredWindowAttributes.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_ubyte,wintypes.DWORD];user.SetLayeredWindowAttributes.restype=wintypes.BOOL
  style=user.GetWindowLongW(hwnd,-20)
  layered=bool(style & 0x80000)
  if value==100 and not layered:
   self.applied_opacity=(hwnd,value);return
  # WebView may recreate or reset its native window attributes.
  if layered and self.applied_opacity==(hwnd,value):
   alpha=ctypes.c_ubyte();flags=wintypes.DWORD()
   user.GetLayeredWindowAttributes.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD),ctypes.POINTER(ctypes.c_ubyte),ctypes.POINTER(wintypes.DWORD)]
   if user.GetLayeredWindowAttributes(hwnd,None,ctypes.byref(alpha),ctypes.byref(flags)) and flags.value & 2 and alpha.value==round(255*value/100):return
  if not layered:
   ctypes.set_last_error(0)
   previous=user.SetWindowLongW(hwnd,-20,style|0x80000)
   if not previous and ctypes.get_last_error():return
  if user.SetLayeredWindowAttributes(hwnd,0,round(255*value/100),2):
   self.applied_opacity=(hwnd,value)
 def check_player(self):
  if self.player is not None and self.player.poll() is not None:
   code=self.player.returncode;self.player=None;self.stop_button.setEnabled(False)
   self.status.setText('Player closed. Click Watch to reopen.' if code==0 else 'Player exited with an error. Check twitch_error.txt or click Watch to retry.')
  else:self.apply_player_opacity()
 def stop_player(self):
  if self.player is not None:
   try:
    if self.player.poll() is None:self.player.terminate()
   except OSError:pass
   self.player=None
  self.applied_opacity=None;self.stop_button.setEnabled(False);self.status.setText('Player stopped. Click Watch to reopen.')
 def shutdown(self):
  self.remember_position();self.timer.stop();self.opacity_save.stop();self.stop_player();self.hide()

class SharedGameLog(QObject):
 # Shared Client.txt discovery for Map Timer and Whisper Control.
 found=Signal(str)
 def __init__(self,owner):
  super().__init__(owner);self.owner=owner;self.log=None;self.busy=False
  saved=owner.s.get('game_log','')
  if saved and Path(saved).is_file():self.log=Path(saved)
  self.found.connect(self.finish)
  self.timer=QTimer(self);self.timer.timeout.connect(self.scan);self.timer.start(30000);self.scan()
 def scan(self):
  if self.busy or (self.log and self.log.is_file()):return
  self.busy=True;saved=self.owner.s.get('game_log','')
  def worker():
   try:result=discover(saved)
   except OSError:result=''
   self.found.emit(result)
  threading.Thread(target=worker,daemon=True).start()
 def finish(self,result):
  self.busy=False
  if result and not (self.log and self.log.is_file()):self.log=Path(result)
 def pick(self):
  filename,_=QFileDialog.getOpenFileName(self.owner,'Select POE2 Client.txt','','Text files (*.txt);;All files (*)')
  if filename:
   self.log=Path(filename);self.owner.s['game_log']=filename;self.owner.save()

class Overlay(QWidget):
 def __init__(self):
  super().__init__();self.setWindowFlags(Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.Window|Qt.WindowSystemMenuHint|Qt.WindowMinimizeButtonHint);self.setAttribute(Qt.WA_TranslucentBackground);self.setWindowTitle('Yogiz POE2 Overlay')
  self.s=dict(font=8,width=480,height=340,x=40,y=80,channel='');self.notes=[''];self.i=0
  try:
   d=json.loads(path.read_text(encoding='utf-8-sig'));self.s.update(d.get('settings',{}));self.notes=d.get('notes') or [''];self.i=max(0,min(int(d.get('index',0)),len(self.notes)-1))
  except FileNotFoundError: pass
  except Exception as e: QMessageBox.warning(self,'Notes could not load',str(e));raise
  self.setStyleSheet('QToolButton,QPushButton {background:#252525;color:white;border:0;padding:5px;} QToolButton:hover,QPushButton:hover {background:#555;} QLabel {color:white;} QPlainTextEdit {background:transparent;color:white;border:0;} QMessageBox {background:#202020;color:white;}')
  layout=QHBoxLayout(self);layout.setContentsMargins(2,2,2,2);layout.setSpacing(4);tools=QVBoxLayout();tools.setSpacing(1);layout.addLayout(tools)
  self.trade=TradeWindow(self);self.guide=SharedGameLog(self);self.decoder=ActDecoder(self);self.speedrun=SpeedrunGuide(self,TradeTitleBar);self.whisper=create_control(self,path.parent);self.twitch=TwitchControls(self);self.dps=create_checker(self,TradeTitleBar);self.map_timer=None;self.flipper=None;self.bundled_price=None;self.macros=Bar(self);self.buttons=[];self.updater=Updater(self);QTimer.singleShot(1800,self.updater.check)
  for symbol,tip,fn in [('↑','Previous note',lambda:self.move_note(-1)),('↓','Next note',lambda:self.move_note(1)),('+','New note',lambda:self.edit(True)),('−','Delete note',self.delete),('✎','Edit note',lambda:self.edit(False)),('▣','Twitch player',self.twitch.toggle),('C','Chat macros: clickable icons and keybinds',self.macros.toggle_bar),('↗','Live Trade',self.toggle_trade),('◷','Map Timer (show / hide)',self.toggle_map_timer),('◈','Act Decoder (automatic layouts)',self.decoder.toggle),('S','Campaign Speedrun',self.speedrun.toggle),('¤','Currency Flipper',self.toggle_flipper),('$','Price Checker',self.toggle_price_checker),('D','Weapon DPS Checker',self.toggle_dps),('⚙','Settings',self.settings),('—','Minimize',self.showMinimized),('×','Close',self.close)]:
   b=QToolButton();b.setText(symbol);b.setToolTip(tip);b.setFixedSize(26,26);b.setFont(QFont('Segoe UI Symbol',11));b.clicked.connect(fn);tools.addWidget(b);
   if tip=='Twitch player':
    pix=QPixmap(24,24);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);p.setPen(Qt.NoPen);p.setBrush(QColor('#9146FF'));p.drawPolygon(QPolygon([QPoint(4,1),QPoint(23,1),QPoint(23,15),QPoint(17,21),QPoint(12,21),QPoint(8,24),QPoint(8,21),QPoint(1,21),QPoint(1,5)]));p.setBrush(QColor('white'));p.drawPolygon(QPolygon([QPoint(6,4),QPoint(20,4),QPoint(20,14),QPoint(16,18),QPoint(12,18),QPoint(9,21),QPoint(9,18),QPoint(6,18)]));p.setBrush(QColor('#9146FF'));p.drawRect(10,7,2,6);p.drawRect(15,7,2,6);p.end();b.setText('');b.setIcon(QIcon(pix));b.setIconSize(QSize(22,22))
   self.buttons.append(b)
  tools.addStretch();right=QVBoxLayout();layout.addLayout(right,1);self.header=QLabel();self.header.setCursor(Qt.SizeAllCursor);self.header.mousePressEvent=self.drag_start;self.header.mouseMoveEvent=self.drag_move;self.header.mouseReleaseEvent=lambda e:self.save();right.addWidget(self.header)
  self.note=QPlainTextEdit();self.note.setReadOnly(True);self.note.setFont(QFont('Segoe UI',int(self.s['font'])));self.note.viewport().setAutoFillBackground(False);right.addWidget(self.note,1)
  bottom=QHBoxLayout();bottom.addStretch();grip=QToolButton(self);grip.setText('◢');grip.setFont(QFont('Segoe UI Symbol',8));grip.setFixedSize(12,12);grip.setStyleSheet('QToolButton {background:transparent;color:white;padding:0;border:0;} QToolButton:hover {background:#555;}');grip.setCursor(Qt.SizeFDiagCursor);grip.setToolTip('Drag to resize');grip.mousePressEvent=self.resize_start;grip.mouseMoveEvent=self.resize_drag;grip.mouseReleaseEvent=self.resize_end;bottom.addWidget(grip);right.addLayout(bottom)
  self.setMinimumSize(320,300);self.resize(max(320,int(self.s['width'])),max(300,int(self.s['height'])));self.move(int(self.s['x']),int(self.s['y']));self.refresh();self.apply_features()
 def feature(self,key):
  return self.s.get('features',{}).get(key,True)
 def apply_features(self):
  notes,twitch=self.feature('notes'),self.feature('twitch')
  for i,key in enumerate(('notes','notes','notes','notes','notes','twitch','macros','trade','map','decoder','speedrun','flipper','price','dps')):
   self.buttons[i].setHidden(not self.feature(key))
  self.dps.set_enabled(self.feature('dps'));self.decoder.set_enabled(self.feature('decoder'))
  if not self.feature('speedrun'):self.speedrun.hide()
  if not self.feature('price') and self.bundled_price:
   self.bundled_price.stop();self.bundled_price.hide()
  if not twitch:
   self.twitch.stop_player();self.twitch.hide()
  self.note.setVisible(notes)
  for b in self.buttons[:5]:b.setEnabled(notes)
  self.refresh()
  if not self.feature('macros'):self.macros.shutdown()
  else:
   self.macros.focus_timer.start();self.macros.hotkeys_active=False;self.macros.update_hotkeys()
   if self.macros.data['visible']:self.macros.show()
  if not self.feature('trade'):
   self.trade.hide();self.trade.alert.hide();self.trade.timer.stop();self.trade.monitor_timer.stop()
   if self.trade.bridge:
    with self.trade.bridge.lock:self.trade.bridge.allowed.clear();self.trade.bridge.commands.clear();self.trade.bridge.data.clear()
  else:
   if self.trade.bridge:
    with self.trade.bridge.lock:self.trade.bridge.allowed=set(self.trade.searches)
   self.trade.timer.start();self.trade.monitor_timer.start()
  for key,window in (('map',self.map_timer),('flipper',self.flipper)):
   if window:
    if self.feature(key):window.timer.start()
    else:window.hide();window.timer.stop()
 def resize_start(self,e):
  if e.button()==Qt.LeftButton:
   self.resize_origin=e.globalPosition().toPoint();self.resize_size=self.size();e.accept()
 def resize_drag(self,e):
  if e.buttons() & Qt.LeftButton and hasattr(self,'resize_origin'):
   delta=e.globalPosition().toPoint()-self.resize_origin;self.resize(max(self.minimumWidth(),self.resize_size.width()+delta.x()),max(self.minimumHeight(),self.resize_size.height()+delta.y()));e.accept()
 def resize_end(self,e):
  if hasattr(self,'resize_origin'):del self.resize_origin;self.save()
  e.accept()
 def start_bundled_price(self):
  if not self.feature('price') or not self.s.get('bundled_price_autostart',True):return
  if self.bundled_price is None:self.bundled_price=BundledPriceChecker(self)
  self.bundled_price.launch()
 def open_price_menu(self):
  if not self.feature('price'):return
  if self.bundled_price is None:self.bundled_price=BundledPriceChecker(self)
  self.bundled_price.open_menu()
 def toggle_trade(self):
  if self.trade.isVisible():self.trade.hide()
  elif self.feature('trade'):self.trade.show();self.trade.raise_()
 def toggle_dps(self):
  if self.dps.isVisible():self.dps.hide()
  else:self.dps.open()
 def toggle_price_checker(self):
  if not self.feature('price'):return
  if self.bundled_price is None:self.bundled_price=BundledPriceChecker(self)
  if self.bundled_price.isVisible():self.bundled_price.hide();return
  self.bundled_price.refresh_status();self.bundled_price.show();self.bundled_price.raise_();self.bundled_price.activateWindow()
 def refresh_external_data(self):
  self.speedrun.fetch()
  if self.feature('flipper'):
   try:
    if self.flipper is None:
     from currency_flipper import CurrencyFlipper
     self.flipper=CurrencyFlipper(TradeTitleBar)
    else:self.flipper.fetch()
   except Exception as exc:print('Currency refresh failed:',exc,file=sys.stderr)
 def toggle_flipper(self):
  try:
   if self.flipper is None:
    from currency_flipper import CurrencyFlipper
    self.flipper=CurrencyFlipper(TradeTitleBar)
   self.flipper.setVisible(not self.flipper.isVisible())
  except Exception as exc:QMessageBox.warning(self,'Currency Flipper',str(exc))
 def toggle_map_timer(self):
  try:
   if self.map_timer is None:self.map_timer=MapTimer(self.guide)
   if self.map_timer.isVisible():self.map_timer.hide()
   else:self.map_timer.show()
  except Exception as exc:
   import traceback
   details=traceback.format_exc()
   try:(path.parent/'map_timer_error.txt').write_text(details,encoding='utf-8')
   except OSError:pass
   dialog=QMessageBox(self);dialog.setWindowFlags(Qt.Dialog|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint);dialog.setAttribute(Qt.WA_TranslucentBackground);dialog.setStyleSheet('QMessageBox{background:transparent;color:white} QLabel{background:transparent;color:white} QPushButton{background:#383838;color:white}');dialog.setText(str(exc)+'\nDetails saved to map_timer_error.txt');dialog.layout().addWidget(TradeTitleBar(dialog,'Yogiz POE2 Overlay | Map Timer'),0,0,1,dialog.layout().columnCount());dialog.exec()
 def drag_start(self,e): self.offset=e.globalPosition().toPoint()-self.pos()
 def drag_move(self,e):
  if e.buttons() & Qt.LeftButton:self.move(e.globalPosition().toPoint()-self.offset)
 def save(self):
  self.s.update(width=self.width(),height=self.height(),x=self.x(),y=self.y());tmp=path.with_suffix('.tmp')
  try: tmp.write_text(json.dumps(dict(notes=self.notes,index=self.i,settings=self.s),ensure_ascii=False),encoding='utf-8');tmp.replace(path)
  except OSError as e: QMessageBox.warning(self,'Save failed',str(e))
 def refresh(self):
  notes=self.feature('notes');self.header.setText(f'Yogiz POE2 Overlay • {self.i+1}/{len(self.notes)}' if notes else 'Yogiz POE2 Overlay');self.note.setPlainText(self.notes[self.i]);self.buttons[0].setEnabled(notes and self.i>0);self.buttons[1].setEnabled(notes and self.i<len(self.notes)-1)
 def move_note(self,d): self.i=max(0,min(len(self.notes)-1,self.i+d));self.refresh();self.save()
 def edit(self,new):
  dlg=QDialog(self);dlg.setStyleSheet('QDialog,QMessageBox,QInputDialog {background:transparent;color:#ffffff;} QLabel {color:#ffffff;background:transparent;} QSpinBox,QLineEdit,QPlainTextEdit,QTextEdit {background:#303030;color:#ffffff;border:1px solid #666;border-radius:3px;padding:4px;selection-background-color:#506b91;selection-color:white;} QPushButton {background:#383838;color:white;border:1px solid #555;padding:6px;} QPushButton:hover {background:#505050;}');dlg.setWindowTitle('New note' if new else 'Edit note');dlg.resize(550,380);l=QVBoxLayout(dlg);editor=QPlainTextEdit('' if new else self.notes[self.i]);l.addWidget(editor);b=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);b.accepted.connect(dlg.accept);b.rejected.connect(dlg.reject);l.addWidget(b)
  if dlg.exec():
   if new:self.notes.append(editor.toPlainText());self.i=len(self.notes)-1
   else:self.notes[self.i]=editor.toPlainText()
   self.refresh();self.save()
 def delete(self):
  if QMessageBox.question(self,'Delete','Delete current note?')==QMessageBox.Yes:
   self.notes.pop(self.i);self.notes=self.notes or [''];self.i=min(self.i,len(self.notes)-1);self.refresh();self.save()
 def import_notes(self):
  filename,_=QFileDialog.getOpenFileName(self,'Import notes',str(path.parent),'JSON files (*.json)')
  if not filename:return
  try:
   d=json.loads(Path(filename).read_text(encoding='utf-8-sig')); notes=d['notes']
   if not isinstance(notes,list) or not notes or not all(isinstance(n,str) for n in notes):raise ValueError('Invalid notes format')
   idx=max(0,min(int(d.get('index',0)),len(notes)-1))
   if QMessageBox.question(self,'Import notes',f'Replace current notes with {len(notes)} imported notes? A backup will be saved.')!=QMessageBox.Yes:return
   if path.exists():shutil.copy2(path,path.with_name('notes-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json'))
   self.notes=notes;self.i=idx;self.refresh();self.save()
  except Exception as e:QMessageBox.warning(self,'Import failed',str(e))
 def install_trade_extension(self):
  import os
  folder=Path(__file__).resolve().parent/'trade-extension'
  if not (folder/'manifest.json').is_file():
   QMessageBox.warning(self,'Chrome extension','Extension files are missing. Please update Yogiz POE2 Overlay.');return
  candidates=[Path(os.environ.get(k,''))/'Google'/'Chrome'/'Application'/'chrome.exe' for k in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA') if os.environ.get(k)]
  chrome=next((str(p) for p in candidates if p.is_file()),shutil.which('chrome.exe'))
  if not chrome:
   QMessageBox.warning(self,'Chrome extension','Chrome was not found. Open chrome://extensions manually.');return
  QApplication.clipboard().setText(str(folder))
  subprocess.Popen([chrome,'chrome://extensions/'])
  os.startfile(str(folder))
  QMessageBox.information(self,'Install Chrome Trade Extension','One-time Chrome setup:\n\n1. Open chrome://extensions (opened for you).\n2. Enable Developer mode at the top right.\n3. Click Load unpacked.\n4. Paste the copied folder path and select the folder.\n5. Open your POE2 trade search and enable Live Search.\n\nAlready installed? Click Reload on the extension after an update, then refresh the trade page.\n\nChrome requires your approval; Yogiz POE2 Overlay cannot silently install the extension.')
 def preview_feature(self,key,checked,button):
  button.setText('Enabled' if checked else 'Disabled')
  self.s.setdefault('features',{})[key]=checked
  self.apply_features();self.save()
 def settings(self):
  existing=getattr(self,'_settings_dialog',None)
  if existing is not None and existing.isVisible():existing.reject();return
  dlg=QDialog(self);self._settings_dialog=dlg;dlg.setStyleSheet('QDialog,QMessageBox,QInputDialog {background:#202020;color:#ffffff;} QLabel {color:#ffffff;background:transparent;} QSpinBox,QLineEdit,QPlainTextEdit,QTextEdit {background:#303030;color:#ffffff;border:1px solid #666;border-radius:3px;padding:4px;selection-background-color:#506b91;selection-color:white;} QPushButton {background:#383838;color:white;border:1px solid #555;padding:6px;} QPushButton:hover {background:#505050;}');dlg.setWindowTitle(f'Settings | Yogiz v{VERSION}');outer=QVBoxLayout(dlg);outer.addWidget(QLabel(f'Installed version: v{VERSION}'));scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setStyleSheet('QScrollArea {background:#202020;border:0;} QScrollBar:vertical {background:#202020;width:10px;} QScrollBar::handle:vertical {background:#666;min-height:24px;} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0px;}');scroll.viewport().setStyleSheet('background:#202020;');body=QWidget();body.setObjectName('settingsBody');body.setStyleSheet('QWidget#settingsBody {background:#202020;} QLabel {color:#ffffff;background:transparent;}');body.setAutoFillBackground(True);l=QFormLayout(body);scroll.setWidget(body);outer.addWidget(scroll);dlg.resize(380,min(720,dlg.screen().availableGeometry().height()-80));fields={}
  for k,label,lo,hi,val in [('font','Font size',8,72,self.s['font'])]:
   spin=QSpinBox();spin.setRange(lo,hi);spin.setValue(int(val));l.addRow(label,spin);fields[k]=spin
  external=QPushButton("Force Update Third-Party Data");external.setAutoDefault(False);external.clicked.connect(self.refresh_external_data);l.addRow(external)
  l.addRow(QLabel('Campaign guide and currency data refresh hourly.'))
  upd=QPushButton("Check for Updates");upd.clicked.connect(lambda:self.updater.check(True));l.addRow(upd)
  speed_alerts=QPushButton("Speedrun Alert Thresholds");speed_alerts.clicked.connect(self.speedrun.alert_settings);l.addRow(speed_alerts)
  imp=QPushButton("Import Notes");imp.clicked.connect(self.import_notes);l.addRow(imp)
  trade_button=QPushButton("Install / Setup Chrome Trade Extension");trade_button.clicked.connect(self.install_trade_extension);l.addRow(trade_button)
  macros_button=QPushButton("Chat Macros: icons and keybinds");macros_button.clicked.connect(self.macros.configure);l.addRow(macros_button)
  price_button=QPushButton("Open Price Checker Settings");price_button.setAutoDefault(False);price_button.setEnabled(self.feature('price'));price_button.clicked.connect(lambda:(dlg.accept(),QTimer.singleShot(150,self.open_price_menu)));l.addRow(price_button)
  whisper_button=QPushButton('Whisper Control & Sound');whisper_button.setAutoDefault(False);whisper_button.clicked.connect(self.whisper.settings);l.addRow(whisper_button)
  dps_button=QPushButton('Weapon DPS Checker / Keybind');dps_button.setAutoDefault(False);dps_button.setEnabled(self.feature('dps'));dps_button.clicked.connect(lambda:(dlg.accept(),QTimer.singleShot(100,self.dps.open)));l.addRow(dps_button)
  l.addRow(QLabel('Enable / Disable Features (applies immediately)'));feature_boxes={}
  for key,label in [('notes','Notes'),('twitch','Twitch player'),('macros','Chat Macros'),('trade','Live Trade'),('map','Map Timer'),('decoder','Automatic Act Decoder'),('speedrun','Campaign Speedrun'),('flipper','Currency Flipper'),('price','Price Checker'),('dps','Weapon DPS Checker')]:
   box=QPushButton();box.setCheckable(True);box.setChecked(self.feature(key));box.setText('Enabled' if box.isChecked() else 'Disabled');box.setAutoDefault(False);box.setDefault(False);box.toggled.connect(lambda checked,b=box,k=key:self.preview_feature(k,checked,b));l.addRow(label,box);feature_boxes[key]=box
  alert_box=QPushButton();alert_box.setCheckable(True);alert_box.setChecked(bool(self.s.get('speed_alerts',False)));alert_box.setText('Enabled' if alert_box.isChecked() else 'Disabled');alert_box.setAutoDefault(False);alert_box.setDefault(False)
  def toggle_speed_alerts(checked):
   self.s['speed_alerts']=bool(checked);alert_box.setText('Enabled' if checked else 'Disabled')
   if not checked:self.speedrun.alert.hide()
   self.save()
  alert_box.toggled.connect(toggle_speed_alerts);l.addRow('Speedrun Alerts',alert_box)
  whisper_box=QPushButton();whisper_box.setCheckable(True);whisper_box.setChecked(bool(self.whisper.config['enabled']));whisper_box.setText('Enabled' if whisper_box.isChecked() else 'Disabled');whisper_box.setAutoDefault(False);whisper_box.setDefault(False)
  def toggle_whisper(checked):
   self.whisper.config['enabled']=bool(checked);self.s['whisper_control']=dict(self.whisper.config);whisper_box.setText('Enabled' if checked else 'Disabled');self.whisper.apply();self.save()
  whisper_box.toggled.connect(toggle_whisper);l.addRow('Whisper Alerts',whisper_box)
  feature_boxes['price'].toggled.connect(price_button.setEnabled)
  feature_boxes['dps'].toggled.connect(dps_button.setEnabled)
  imp.setEnabled(self.feature('notes'));trade_button.setEnabled(self.feature('trade'));macros_button.setEnabled(self.feature('macros'))
  b=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);b.accepted.connect(dlg.accept);b.rejected.connect(dlg.reject);outer.addWidget(b)
  dlg.setWindowModality(Qt.NonModal);dlg.setModal(False)
  def finish_settings(result):
   self._settings_dialog=None
   if result==QDialog.Accepted:self.s['features']={k:b.isChecked() for k,b in feature_boxes.items()};self.apply_features();self.s['font']=fields['font'].value();self.note.setFont(QFont('Segoe UI',self.s['font']));self.save()
   dlg.deleteLater()
  dlg.finished.connect(finish_settings);dlg.show()
 def closeEvent(self,e):self.decoder.shutdown();self.dps.shutdown();self.twitch.shutdown();self.save();self.whisper.shutdown();self.bundled_price and self.bundled_price.stop();self.map_timer and self.map_timer.close();self.trade.alert.close();self.trade.close();self.macros.shutdown();self.guide.timer.stop();e.accept();QApplication.quit()
if sys.platform=='win32':
 import ctypes
 ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Yogiz.Poe2.Overlay')
class WindowTransparency(QObject):
 def eventFilter(self,obj,event):
  if event.type()==QEvent.Show and isinstance(obj,QWidget) and obj.isWindow():
   if obj.property('opaqueInteractive'):
    return False
   if obj.windowType() in (Qt.Popup,Qt.ToolTip):
    obj.setAttribute(Qt.WA_TranslucentBackground,False)
    obj.setWindowOpacity(1.0)
    obj.setAutoFillBackground(True)
    obj.setStyleSheet(obj.styleSheet()+'\nQAbstractItemView {background:#202020;color:white;selection-background-color:#555;selection-color:white;}')
    return False
   obj.setWindowOpacity(1.0)
   obj.setAttribute(Qt.WA_TranslucentBackground,True)
   if obj.objectName()!='transparentOverlayWindow':obj.setStyleSheet(obj.styleSheet()+'\nQWidget#transparentOverlayWindow { background: transparent; }')
   obj.setObjectName('transparentOverlayWindow')
   obj.setAutoFillBackground(False)
  return False

app=QApplication(sys.argv)
# Keep the Windows mutex alive for the lifetime of this process.
if sys.platform=='win32':
 import ctypes
 kernel=ctypes.WinDLL('kernel32',use_last_error=True)
 kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p];kernel.CreateMutexW.restype=ctypes.c_void_p
 instance_mutex=kernel.CreateMutexW(None,False,'Local\\YogizPOE2Overlay.SingleInstance')
 if not instance_mutex or ctypes.get_last_error()==183:
  QMessageBox.information(None,'Yogiz POE2 Overlay','Yogiz POE2 Overlay is already running, or the instance lock is unavailable.');sys.exit(0)
transparency_filter=WindowTransparency(app);app.installEventFilter(transparency_filter)
app.setFont(QFont("Segoe UI",8))
# Use the original game icon extracted by the launcher, or a user supplied ICO.
icon_path=path.parent/'poe2.ico'
if icon_path.exists(): app.setWindowIcon(QIcon(str(icon_path)))
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();w=Overlay();w.show();QTimer.singleShot(2200,w.start_bundled_price);QTimer.singleShot(3000,w.refresh_external_data)
# Restrict topmost overlay windows to the game or their own interactive dialogs.
def sync_game_topmost():
 if sys.platform!='win32':return
 import ctypes
 from ctypes import wintypes
 u=ctypes.windll.user32
 u.GetForegroundWindow.restype=wintypes.HWND
 u.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT]
 fg=u.GetForegroundWindow()
 title=ctypes.create_unicode_buffer(512);u.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int];u.GetWindowTextW(fg,title,512)
 pid=wintypes.DWORD();u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)];u.GetWindowThreadProcessId(fg,ctypes.byref(pid))
 import os
 foreground_title=title.value.strip().lower()
 game=foreground_title.startswith('path of exile 2')
 # Identify the game by executable as well as title (Steam and alternate titles).
 if not game and pid.value:
  try:
   k=ctypes.windll.kernel32
   k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
   k.OpenProcess.restype=wintypes.HANDLE
   k.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
   k.CloseHandle.argtypes=[wintypes.HANDLE]
   handle=k.OpenProcess(0x1000,False,pid.value)
   if handle:
    try:
     path=ctypes.create_unicode_buffer(1024);size=wintypes.DWORD(len(path))
     if k.QueryFullProcessImageNameW(handle,0,path,ctypes.byref(size)):
      exe=os.path.basename(path.value).lower()
      game=exe.startswith('pathofexile') and exe.endswith('.exe')
    finally:k.CloseHandle(handle)
  except (OSError,ValueError):pass
 # Keep our visible windows above compatible companion overlays without activating them.
 companion=foreground_title.startswith(('poe overlay','poe2 overlay','path of exile overlay'))
 own=pid.value==os.getpid()
 # Keep the macro preference separate from temporary focus visibility.
 bar=w.macros
 if not app.activePopupWidget() and not app.activeModalWidget():
  if w.feature('macros') and bar.data['visible'] and (game or own):
   bar.setAttribute(Qt.WA_ShowWithoutActivating,True)
   if not bar.isVisible():bar.show()
   u.SetWindowPos(int(bar.winId()),-1,0,0,0,0,0x0013)
  elif bar.isVisible():bar.hide()
 # Let Qt manage popup and modal stacking while a menu or dialog is active.
 if app.activePopupWidget() or app.activeModalWidget():return
 for widget in app.topLevelWidgets():
  if not widget.isVisible() or widget.isMinimized() or widget.windowType() in (Qt.Popup,Qt.ToolTip):continue
  hwnd=int(widget.winId());desired=game or own or companion
  # Macro bar must never remain topmost over unrelated applications.
  if widget is w.macros:continue
  # Reassert while the game is focused: other overlays can change z-order.
  if desired or getattr(widget,'_game_topmost',None)!=desired:
   if u.SetWindowPos(hwnd,-1 if desired else -2,0,0,0,0,0x0013):widget._game_topmost=desired
# Hide visible overlay windows when the game exits; restore only those windows.
class GameVisibility(QObject):
 checked=Signal(object)
 def __init__(self):
  super().__init__(app);self.running=None;self.busy=False;self.hidden=[]
  self.checked.connect(self.apply)
  self.timer=QTimer(self);self.timer.timeout.connect(self.check);self.timer.start(3000);self.check()
 def check(self):
  if self.busy or sys.platform!='win32':return
  self.busy=True
  def worker():
   import subprocess
   result=None
   try:
    output=subprocess.check_output(['tasklist','/FO','CSV','/NH'],creationflags=0x08000000,timeout=8,text=True,errors='replace')
    import csv
    result=any(row and row[0].lower().startswith('pathofexile') and row[0].lower().endswith('.exe') for row in csv.reader(output.splitlines()))
   except (OSError,subprocess.SubprocessError):pass
   self.checked.emit(result)
  threading.Thread(target=worker,daemon=True).start()
 def apply(self,running):
  self.busy=False
  if running is None:return
  if not running:
   for widget in app.topLevelWidgets():
    if widget.isVisible() and not widget.isMinimized() and not isinstance(widget,QDialog) and widget.windowType() not in (Qt.Popup,Qt.ToolTip):
     if widget not in self.hidden:self.hidden.append(widget)
     widget.hide()
  elif self.running is not True:
   hidden,self.hidden=self.hidden,[]
   for widget in hidden:
    try:
     widget.setAttribute(Qt.WA_ShowWithoutActivating,True);widget.show()
    except RuntimeError:pass
  self.running=running
app.setQuitOnLastWindowClosed(False)
game_visibility=GameVisibility()
focus_timer=QTimer(app);focus_timer.timeout.connect(sync_game_topmost);focus_timer.start(150);sync_game_topmost()
sys.exit(app.exec())
