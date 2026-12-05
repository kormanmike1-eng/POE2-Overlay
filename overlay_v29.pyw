import sys,json,re,threading,html,subprocess,shutil
from datetime import datetime
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs
from PySide6.QtCore import Qt,QUrl,QTimer,QObject,QEvent
from PySide6.QtGui import QFont,QColor,QIcon,QPixmap,QPainter,QPolygon,QPen
from PySide6.QtCore import QPoint,QSize,Signal
from PySide6.QtWidgets import *
from campaign import Guide
from chat_macros import Bar
from updater import Updater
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

class ExiledExchangeComponent(QWidget):
 """Launch the unmodified upstream portable release as a separate price-check engine."""
 completed=Signal(object)
 VERSION='0.16.3'
 URL='https://github.com/Kvan7/Exiled-Exchange-2/releases/download/v0.16.3/Exiled-Exchange-2-0.16.3.exe'
 SHA256='b136fa3f5d8fe9c80a782843f2401306c57c98b17c6746d59dfc608f7ab4e3aa'
 SIZE=107580546
 def __init__(self,owner):
  super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
  self.owner=owner;self.busy=False;self.resize(490,310)
  self.setStyleSheet('QLabel {color:white;} QPushButton {background:#333;color:white;padding:7px;}')
  layout=QVBoxLayout(self);layout.addWidget(TradeTitleBar(self,'Yogiz POE2 Overlay | Exiled Exchange 2'))
  info=QLabel('Use the original Exiled Exchange 2 price checker, including its item parser, filters and trade interface. It runs in its own overlay window.');info.setWordWrap(True);layout.addWidget(info)
  self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
  self.launch_button=QPushButton('Download and launch official Exiled Exchange 2 (108 MB)');self.launch_button.clicked.connect(self.launch);layout.addWidget(self.launch_button)
  b=QPushButton('Official source and releases');b.clicked.connect(self.open_source);layout.addWidget(b)
  b=QPushButton('Use built-in Price Checker instead');b.clicked.connect(self.use_builtin);layout.addWidget(b)
  note=QLabel('Ctrl+D is the upstream default. Configure shortcuts in Exiled Exchange 2 itself. Review its F5/F9 chat shortcuts for conflicts. Close other copies before launching. Upstream: Kvan7 / Awakened PoE Trade contributors, MIT license.');note.setWordWrap(True);layout.addWidget(note)
  self.completed.connect(self.finished);self.refresh_status()
 @property
 def executable(self):
  return path.parent/'exiled-exchange-2'/('Exiled-Exchange-2-'+self.VERSION+'.exe')
 def refresh_status(self):
  self.status.setText('Official component '+self.VERSION+' | '+('Downloaded; verified before launch.' if self.executable.is_file() else 'One-time download from upstream GitHub.'))
  self.launch_button.setText('Launch Exiled Exchange 2' if self.executable.is_file() else 'Download and launch official Exiled Exchange 2 (108 MB)')
 def open_source(self):
  import webbrowser
  webbrowser.open('https://github.com/Kvan7/Exiled-Exchange-2')
 def launch(self):
  if self.busy:return
  if sys.platform!='win32':self.status.setText('This integration requires Windows.');return
  self.busy=True;self.launch_button.setEnabled(False);self.status.setText('Preparing official Exiled Exchange 2. Please wait...')
  target=self.executable
  def work():
   import hashlib,urllib.request,tempfile,os
   temporary=None
   try:
    def valid(file):
     if not file.is_file() or file.stat().st_size!=self.SIZE:return False
     digest=hashlib.sha256()
     with file.open('rb') as stream:
      for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
     return digest.hexdigest()==self.SHA256
    if not valid(target):
     target.parent.mkdir(parents=True,exist_ok=True)
     digest=hashlib.sha256();total=0
     req=urllib.request.Request(self.URL,headers={'User-Agent':'Yogiz POE2 Overlay'})
     with tempfile.NamedTemporaryFile(dir=target.parent,suffix='.part',delete=False) as output:
      temporary=Path(output.name)
      with urllib.request.urlopen(req,timeout=60) as response:
       while True:
        chunk=response.read(1024*1024)
        if not chunk:break
        total+=len(chunk)
        if total>self.SIZE:raise ValueError('Unexpected upstream file size.')
        digest.update(chunk);output.write(chunk)
     if total!=self.SIZE or digest.hexdigest()!=self.SHA256:raise ValueError('Upstream SHA256 verification failed. File was not launched.')
     os.replace(temporary,target);temporary=None
    self.completed.emit({'ok':True})
   except Exception as exc:self.completed.emit({'ok':False,'error':str(exc)})
   finally:
    if temporary is not None:
     try:temporary.unlink(missing_ok=True)
     except OSError:pass
  threading.Thread(target=work,daemon=True).start()
 def finished(self,result):
  self.busy=False;self.launch_button.setEnabled(True);self.refresh_status()
  if not result['ok']:self.status.setText(result['error']);return
  if not self.owner.feature('price'):self.status.setText('Price Checker is disabled. Enable it before launching.');return
  try:
   subprocess.Popen([str(self.executable)],cwd=str(self.executable.parent))
  except OSError as exc:self.status.setText('Launch failed: '+str(exc));return
  self.owner.s['price_engine']='exiled';self.owner.save()
  if self.owner.price_checker:self.owner.price_checker.hide()
  self.status.setText('Launch requested. Wait for the Exiled Exchange 2 startup banner, then hover an item and press Ctrl+D. Built-in shortcut is disabled to avoid conflicts.')
 def use_builtin(self):
  if self.busy:self.status.setText('Wait for the download to finish.');return
  QMessageBox.information(self,'Yogiz POE2 Overlay','Close Exiled Exchange 2 from its system tray before using the built-in shortcut.')
  self.owner.s['price_engine']='builtin';self.owner.save();self.hide();self.owner.toggle_price_checker()


class PriceChecker(QWidget):
 result_ready=Signal(object)
 def __init__(self,owner):
  super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
  self.owner=owner;self.resize(680,620);self.setMinimumSize(420,350)
  self.busy=False;self.generation=0;self.trade_link='';self.stats_cache=None;self.retry_at=0
  self.setStyleSheet('QLabel,QCheckBox {color:white;} QLineEdit,QPlainTextEdit,QTreeWidget,QComboBox {background:#202020;color:white;} QHeaderView::section {background:#303030;color:white;} QPushButton {background:#333;color:white;padding:5px;}')
  l=QVBoxLayout(self);l.addWidget(TradeTitleBar(self,'Yogiz POE2 Overlay | Price Checker'))
  top=QHBoxLayout();top.addWidget(QLabel('League'));self.league=QLineEdit(owner.s.get('price_league','Forbidden Rites'));top.addWidget(self.league,1)
  self.keybind_button=QPushButton();self.keybind_button.clicked.connect(self.configure_keybind);top.addWidget(self.keybind_button);l.addLayout(top);self.refresh_keybind()
  upstream=QPushButton('Use Exiled Exchange 2');upstream.clicked.connect(owner.open_exiled_exchange);l.addWidget(upstream)
  self.item_label=QLabel('Hover an item and use your shortcut.');self.item_label.setWordWrap(True);l.addWidget(self.item_label)
  self.raw=QPlainTextEdit();self.raw.setPlaceholderText('Optional: paste copied item text here.');self.raw.setMaximumHeight(85);self.raw.hide()
  row=QHBoxLayout();b=QPushButton('Item text');b.clicked.connect(lambda:self.raw.setVisible(not self.raw.isVisible()));row.addWidget(b)
  b=QPushButton('Read clipboard');b.clicked.connect(self.read_clipboard);row.addWidget(b)
  self.mode=QComboBox();self.mode.addItems(['Quick Price','Selected Modifiers','Broad Search','Crafting Base']);row.addWidget(self.mode,1);l.addLayout(row);l.addWidget(self.raw)
  self.mods=QTreeWidget();self.mods.setHeaderLabels(['Select modifier','Min','Max']);self.mods.setRootIsDecorated(False);self.mods.setMaximumHeight(180);self.mods.header().setSectionResizeMode(0,QHeaderView.Stretch);self.mods.setColumnWidth(1,65);self.mods.setColumnWidth(2,65);l.addWidget(self.mods)
  self.status=QLabel('Prices are comparable asking prices, not confirmed sales.');self.status.setWordWrap(True);l.addWidget(self.status)
  self.listings=QTreeWidget();self.listings.setRootIsDecorated(False);self.listings.setHeaderLabels(['Comparable item','Price','Item level']);self.listings.header().setSectionResizeMode(0,QHeaderView.Stretch);l.addWidget(self.listings,1)
  row=QHBoxLayout();self.search_button=QPushButton('Check market price');self.search_button.clicked.connect(self.search);row.addWidget(self.search_button)
  self.open_button=QPushButton('Open official trade');self.open_button.setEnabled(False);self.open_button.clicked.connect(self.open_trade);row.addWidget(self.open_button);l.addLayout(row)
  grip=QSizeGrip(self);l.addWidget(grip,0,Qt.AlignRight)
  self.result_ready.connect(self.finish_search);self.raw.textChanged.connect(self.parse);self.parse()
 def refresh_keybind(self):
  s=self.owner.s
  self.keybind_button.setText('Keybind: '+s.get('price_modifier','Ctrl')+'+'+s.get('price_key','D') if s.get('price_hotkey_enabled',True) else 'Keybind: disabled')
 def configure_keybind(self):
  dlg=QDialog(self);dlg.setWindowTitle('Yogiz POE2 Overlay | Price Checker Settings')
  layout=QFormLayout(dlg);enabled=QCheckBox('Enable shortcut');enabled.setChecked(self.owner.s.get('price_hotkey_enabled',True));layout.addRow(enabled)
  modifier=QComboBox();modifier.addItems(['Ctrl','Alt','Shift']);modifier.setCurrentText(self.owner.s.get('price_modifier','Ctrl'));layout.addRow('Modifier',modifier)
  key=QComboBox();key.addItems(list('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')+['F'+str(i) for i in range(1,13)]);key.setCurrentText(self.owner.s.get('price_key','D'));layout.addRow('Key',key)
  reset=QPushButton('Reset to Ctrl+D')
  def defaults():
   enabled.setChecked(True);modifier.setCurrentText('Ctrl');key.setCurrentText('D')
  reset.clicked.connect(defaults);layout.addRow(reset)
  layout.addRow(QLabel('Hover an item in POE2, press and release the shortcut.'))
  buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject);layout.addRow(buttons)
  if dlg.exec():
   if modifier.currentText()=='Ctrl' and key.currentText()=='C':
    QMessageBox.warning(self,'Price Checker','Ctrl+C is reserved for copying items.');return
   self.owner.s.update(price_modifier=modifier.currentText(),price_key=key.currentText(),price_hotkey_enabled=enabled.isChecked());self.owner.save();self.refresh_keybind()
 def read_clipboard(self):
  self.capture_item(QApplication.clipboard().text())
 def capture_item(self,text):
  self.raw.setPlainText(text);self.parse()
  self.show();self.raise_()
  if self.base:self.search()
 def parse(self):
  self.generation+=1;self.mods.clear();self.listings.clear();self.trade_link='';self.open_button.setEnabled(False)
  self.base='';self.name='';self.rarity='';self.item_level=None
  sections=re.split(r'(?m)^-{8,}\s*$',self.raw.toPlainText())
  header=[line.strip() for line in sections[0].splitlines() if line.strip()]
  for i,line in enumerate(header):
   if line.startswith('Rarity:'):
    self.rarity=line.split(':',1)[1].strip();names=header[i+1:]
    if names:self.base=names[-1];self.name=names[0] if self.rarity=='Unique' else ''
    break
  for section in sections[1:]:
   lines=[line.strip() for line in section.splitlines() if line.strip()]
   for line in lines:
    match=re.fullmatch(r'Item Level:\s*(\d+)',line)
    if match:self.item_level=int(match.group(1))
   if not lines or any(line.startswith(('Requirements:','Item Level:','Sockets:','Quality:','Stack Size:','Level:','Unidentified','Corrupted','Note:')) for line in lines):continue
   for line in lines:
    if ':' in line or line.startswith(('Right click','Place into','Can be','This item')):continue
    if not re.search(r'\d',line):continue
    numbers=re.findall(r'-?\d+(?:\.\d+)?',line)
    value=numbers[0] if len(numbers)==1 else ''
    item=QTreeWidgetItem([line,value,'']);item.setFlags(item.flags()|Qt.ItemIsUserCheckable|Qt.ItemIsEditable);item.setCheckState(0,Qt.Unchecked);self.mods.addTopLevelItem(item)
  self.item_label.setText(' | '.join(filter(None,[self.name,self.base,self.rarity,'Item level '+str(self.item_level) if self.item_level else ''])) if self.base else 'Hover an item and use your shortcut.')
  self.status.setText('Ready to compare listings.' if self.base else 'No recognized item text.')
 def open_trade(self):
  if self.trade_link:
   import webbrowser
   webbrowser.open(self.trade_link)
 def search(self):
  import time,urllib.request,urllib.error,statistics
  from urllib.parse import quote
  if not self.base:return
  if self.busy:
   self.status.setText('Previous search still running. Click Check market price when it finishes.');return
  if time.monotonic()<self.retry_at:
   self.status.setText('Trade cooldown active. Retry in '+str(int(self.retry_at-time.monotonic())+1)+' seconds.');return
  league=self.league.text().strip()
  if not league:self.status.setText('Select your league first.');return
  self.owner.s['price_league']=league;self.owner.save()
  mode=self.mode.currentText();selected=[]
  if mode=='Selected Modifiers':
   for i in range(self.mods.topLevelItemCount()):
    item=self.mods.topLevelItem(i)
    if item.checkState(0)!=Qt.Checked:continue
    try:
     bounds={k:float(item.text(j)) for k,j in [('min',1),('max',2)] if item.text(j).strip()}
     if 'min' in bounds and 'max' in bounds and bounds['min']>bounds['max']:raise ValueError()
    except ValueError:self.status.setText('Invalid modifier range: '+item.text(0));return
    selected.append((item.text(0),bounds))
   if not selected:self.status.setText('Select at least one modifier first.');return
  query={'query':{'status':{'option':'online'},'type':self.base},'sort':{'price':'asc'}}
  if self.name and mode!='Broad Search':query['query']['name']=self.name
  filters={}
  if mode!='Broad Search' and self.rarity.lower() in ('normal','magic','rare','unique'):
   filters['type_filters']={'filters':{'rarity':{'option':self.rarity.lower()}}}
  if mode=='Crafting Base' and self.item_level:
   filters['misc_filters']={'filters':{'ilvl':{'min':self.item_level}}}
  if filters:query['query']['filters']=filters
  generation=self.generation;self.busy=True;self.search_button.setEnabled(False);self.listings.clear();self.trade_link='';self.open_button.setEnabled(False)
  self.status.setText('Searching '+league+' | '+mode+'...')
  def work():
   result={'generation':generation,'rows':[],'link':'','cooldown':2}
   try:
    def request(url,data=None):
     req=urllib.request.Request(url,data=json.dumps(data).encode() if data is not None else None,headers={'User-Agent':'Yogiz POE2 Overlay Price Checker','Content-Type':'application/json','Accept':'application/json'})
     with urllib.request.urlopen(req,timeout=15) as response:return json.load(response)
    root='https://www.pathofexile.com/api/trade2'
    if selected:
     if self.stats_cache is None:self.stats_cache=request(root+'/data/stats')
     entries=[e for group in self.stats_cache['result'] for e in group['entries']]
     stat_filters=[]
     for line,bounds in selected:
      kind='implicit' if line.endswith(' (implicit)') else 'explicit'
      normalized=re.sub(r'-?\d+(?:\.\d+)?','#',re.sub(r' \((implicit|explicit)\)$','',line.strip()))
      matches=[e for e in entries if e.get('text')==normalized and e.get('id','').startswith(kind+'.')]
      if len(matches)!=1:raise ValueError('Cannot uniquely match modifier: '+line)
      stat={'id':matches[0]['id']}
      if bounds:stat['value']=bounds
      stat_filters.append(stat)
     query['query']['stats']=[{'type':'and','filters':stat_filters}]
    found=request(root+'/search/poe2/'+quote(league,safe=''),query)
    ids=found.get('result',[])[:10]
    if found.get('id'):result['link']='https://www.pathofexile.com/trade2/search/poe2/'+quote(league,safe='')+'/'+quote(found['id'],safe='')
    if not ids:raise ValueError('No comparable listings found.')
    listings=request(root+'/fetch/'+','.join(ids)+'?query='+quote(found['id'])+'&realm=poe2')
    groups={}
    for entry in listings.get('result',[]):
     price=entry.get('listing',{}).get('price') or {};item=entry.get('item') or {};amount=price.get('amount');currency=price.get('currency')
     if not isinstance(amount,(int,float)) or not currency or amount<=0:continue
     groups.setdefault(currency,[]).append(amount)
     result['rows'].append([' '.join(filter(None,[item.get('name'),item.get('typeLine')])) or 'Comparable item',f'{amount:g} {currency}',str(item.get('ilvl',''))])
    if not groups:raise ValueError('No priced listings returned.')
    lines=[f'{mode}: {len(result["rows"])} of {found.get("total",len(ids))} matches. Asking prices, not sales.']
    for currency,values in groups.items():lines.append(f'{currency}: low {min(values):g} | sample median {statistics.median(values):g} ({len(values)} listings)')
    if mode=='Quick Price' and 'name' not in query['query']:lines.append('Base and rarity comparison only. Select modifiers for a closer match.')
    result['message']='\n'.join(lines)
   except urllib.error.HTTPError as exc:
    result['message']=f'Official trade request failed ({exc.code}).'
    if exc.code==429:
     try:result['cooldown']=max(60,int(exc.headers.get('Retry-After','60')))
     except ValueError:result['cooldown']=60
     result['message']+=' Rate limited. Wait before retrying.'
    elif exc.code in (401,403):result['message']+=' Access denied by official trade. Use the official site.'
   except Exception as exc:result['message']=str(exc)
   self.result_ready.emit(result)
  threading.Thread(target=work,daemon=True).start()
 def finish_search(self,result):
  import time
  self.busy=False;self.search_button.setEnabled(True);self.retry_at=time.monotonic()+result['cooldown']
  if result['generation']!=self.generation:
   self.status.setText('Item changed. Check market price for the current item.');return
  self.status.setText(result['message']);self.trade_link=result['link'];self.open_button.setEnabled(bool(self.trade_link))
  for row in result['rows']:self.listings.addTopLevelItem(QTreeWidgetItem(row))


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


class PriceHotkey(QObject):
 def __init__(self,owner):
  super().__init__(owner);self.owner=owner;self.pressed=False;self.pending=None;self.capture=None
  self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(40)
 def poll(self):
  if sys.platform!='win32':return
  import ctypes,time
  from ctypes import wintypes
  u=ctypes.windll.user32
  u.GetForegroundWindow.restype=wintypes.HWND
  u.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
  u.GetClipboardSequenceNumber.restype=wintypes.DWORD
  fg=u.GetForegroundWindow();title=ctypes.create_unicode_buffer(512);u.GetWindowTextW(fg,title,512)
  s=self.owner.s
  if not self.owner.feature('price') or s.get('price_engine')=='exiled' or not s.get('price_hotkey_enabled',True) or title.value.strip().lower()!='path of exile 2':
   self.pressed=False;self.pending=None;self.capture=None;return
  def down(v):return bool(u.GetAsyncKeyState(v)&0x8000)
  if self.capture:
   previous,deadline=self.capture
   if u.GetClipboardSequenceNumber()!=previous:
    self.capture=None
    item=QApplication.clipboard().text()
    if 'Rarity:' in item and '--------' in item:
     if self.owner.price_checker is None:self.owner.price_checker=PriceChecker(self.owner)
     self.owner.price_checker.capture_item(item)
   elif time.monotonic()>deadline:self.capture=None
   return
  mod={'Ctrl':0x11,'Alt':0x12,'Shift':0x10}.get(s.get('price_modifier','Ctrl'),0x11)
  key=s.get('price_key','D')
  vk=0x70+int(key[1:])-1 if re.fullmatch(r'F(?:[1-9]|1[0-2])',key) else ord(key) if re.fullmatch(r'[A-Z0-9]',key) else ord('D')
  active=down(mod) and down(vk) and not any(down(v) for v in (0x10,0x11,0x12) if v!=mod)
  if active and not self.pressed:self.pending=(fg,time.monotonic()+3,vk)
  self.pressed=active
  if self.pending:
   window,deadline,trigger=self.pending
   if fg!=window or time.monotonic()>deadline:self.pending=None
   elif not any(down(v) for v in (0x10,0x11,0x12,trigger)):
    self.pending=None
    self.capture=(u.GetClipboardSequenceNumber(),time.monotonic()+1.5)
    # One standard item-copy action per explicitly pressed shortcut.
    u.keybd_event(0x11,0,0,0);u.keybd_event(0x43,0,0,0);u.keybd_event(0x43,0,2,0);u.keybd_event(0x11,0,2,0)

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
  self.trade=TradeWindow(self);self.guide=Guide();self.map_timer=None;self.flipper=None;self.price_checker=None;self.exiled_exchange=None;self.macros=Bar(self);self.buttons=[];self.updater=Updater(self);QTimer.singleShot(1800,self.updater.check)
  for symbol,tip,fn in [('↑','Previous note',lambda:self.move_note(-1)),('↓','Next note',lambda:self.move_note(1)),('+','New note',lambda:self.edit(True)),('−','Delete note',self.delete),('✎','Edit note',lambda:self.edit(False)),('▣','Switch Notes / Twitch',self.toggle),('▤','Show / hide campaign (auto updates every 6h)',self.toggle_guide),('C','Chat macros: clickable icons and keybinds',self.macros.toggle_bar),('↗','Live Trade',self.trade.show),('◷','Map Timer (show / hide)',self.toggle_map_timer),('¤','Currency Flipper',self.toggle_flipper),('$','Price Checker',self.toggle_price_checker),('⚙','Settings',self.settings),('—','Minimize',self.showMinimized),('×','Close',self.close)]:
   b=QToolButton();b.setText(symbol);b.setToolTip(tip);b.setFixedSize(26,26);b.setFont(QFont('Segoe UI Symbol',11));b.clicked.connect(fn);tools.addWidget(b);
   if tip=='Switch Notes / Twitch':
    pix=QPixmap(24,24);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);p.setPen(Qt.NoPen);p.setBrush(QColor('#9146FF'));p.drawPolygon(QPolygon([QPoint(4,1),QPoint(23,1),QPoint(23,15),QPoint(17,21),QPoint(12,21),QPoint(8,24),QPoint(8,21),QPoint(1,21),QPoint(1,5)]));p.setBrush(QColor('white'));p.drawPolygon(QPolygon([QPoint(6,4),QPoint(20,4),QPoint(20,14),QPoint(16,18),QPoint(12,18),QPoint(9,21),QPoint(9,18),QPoint(6,18)]));p.setBrush(QColor('#9146FF'));p.drawRect(10,7,2,6);p.drawRect(15,7,2,6);p.end();b.setText('');b.setIcon(QIcon(pix));b.setIconSize(QSize(22,22))
   self.buttons.append(b)
  tools.addStretch();right=QVBoxLayout();layout.addLayout(right,1);self.header=QLabel();self.header.setCursor(Qt.SizeAllCursor);self.header.mousePressEvent=self.drag_start;self.header.mouseMoveEvent=self.drag_move;self.header.mouseReleaseEvent=lambda e:self.save();right.addWidget(self.header)
  self.stack=QStackedWidget();right.addWidget(self.stack,1);self.note=QPlainTextEdit();self.note.setReadOnly(True);self.note.setFont(QFont('Segoe UI',int(self.s['font'])));self.note.viewport().setAutoFillBackground(False);self.stack.addWidget(self.note)
  self.video=QWidget();v=QVBoxLayout(self.video);v.setContentsMargins(0,0,0,0);r=QHBoxLayout();self.channel=QLineEdit(str(self.s['channel']));self.channel.setPlaceholderText('Twitch channel or URL');r.addWidget(self.channel);go=QPushButton('Watch');go.clicked.connect(self.watch);r.addWidget(go);v.addLayout(r);self.player=None;self.status=QLabel('Watch opens the always-on-top Edge player.');self.status.setWordWrap(True);v.addWidget(self.status,1);self.stack.addWidget(self.video);self.channel.returnPressed.connect(self.watch)
  bottom=QHBoxLayout();bottom.addStretch();grip=QToolButton(self);grip.setText('◢');grip.setFont(QFont('Segoe UI Symbol',8));grip.setFixedSize(12,12);grip.setStyleSheet('QToolButton {background:transparent;color:white;padding:0;border:0;} QToolButton:hover {background:#555;}');grip.setCursor(Qt.SizeFDiagCursor);grip.setToolTip('Drag to resize');grip.mousePressEvent=self.resize_start;grip.mouseMoveEvent=self.resize_drag;grip.mouseReleaseEvent=self.resize_end;bottom.addWidget(grip);right.addLayout(bottom)
  self.setMinimumSize(320,300);self.resize(max(320,int(self.s['width'])),max(300,int(self.s['height'])));self.move(int(self.s['x']),int(self.s['y']));self.refresh();self.apply_features()
 def feature(self,key):
  return self.s.get('features',{}).get(key,True)
 def apply_features(self):
  notes,twitch=self.feature('notes'),self.feature('twitch')
  for i,key in enumerate(('notes','notes','notes','notes','notes','switch','campaign','macros','trade','map','flipper','price')):
   self.buttons[i].setHidden(not (notes and twitch if key=='switch' else self.feature(key)))
  if not self.feature('price'):
   if self.price_checker:self.price_checker.hide()
   if self.exiled_exchange:self.exiled_exchange.hide()
  if not twitch:self.stop_player()
  if not notes and twitch:self.stack.setCurrentIndex(1)
  elif not twitch:self.stack.setCurrentIndex(0)
  self.stack.setVisible(notes or twitch)
  self.header.setText('Yogiz POE2 Overlay')
  if notes or twitch:self.refresh()
  for b in self.buttons[:5]:b.setEnabled(self.stack.currentIndex()==0)
  if not self.feature('campaign'):
   self.guide.hide_guide();self.guide.pause_clock()
  self.guide.log_timer.start() if self.feature('campaign') or self.feature('map') else self.guide.log_timer.stop()
  self.guide.update_timer.start() if self.feature('campaign') else self.guide.update_timer.stop()
  self.guide.feature_enabled=self.feature('campaign')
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
 def open_exiled_exchange(self):
  if not self.feature('price'):return
  if self.exiled_exchange is None:self.exiled_exchange=ExiledExchangeComponent(self)
  self.exiled_exchange.show();self.exiled_exchange.raise_()
 def toggle_price_checker(self):
  if not self.feature('price'):return
  if self.s.get('price_engine')=='exiled':self.open_exiled_exchange();return
  if self.price_checker is None:self.price_checker=PriceChecker(self)
  self.price_checker.show();self.price_checker.read_clipboard()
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
 def toggle_guide(self):
  if self.guide.isVisible():self.guide.hide_guide()
  else:self.guide.dismissed_zone=None;self.guide.show();self.guide.raise_()
 def drag_start(self,e): self.offset=e.globalPosition().toPoint()-self.pos()
 def drag_move(self,e):
  if e.buttons() & Qt.LeftButton:self.move(e.globalPosition().toPoint()-self.offset)
 def save(self):
  self.s.update(width=self.width(),height=self.height(),x=self.x(),y=self.y());tmp=path.with_suffix('.tmp')
  try: tmp.write_text(json.dumps(dict(notes=self.notes,index=self.i,settings=self.s),ensure_ascii=False),encoding='utf-8');tmp.replace(path)
  except OSError as e: QMessageBox.warning(self,'Save failed',str(e))
 def refresh(self):
  self.header.setText(f'Yogiz POE2 Overlay • {self.i+1}/{len(self.notes)}' if self.stack.currentIndex()==0 else 'Yogiz POE2 Overlay • Twitch');self.note.setPlainText(self.notes[self.i]);self.buttons[0].setEnabled(self.i>0 and self.stack.currentIndex()==0);self.buttons[1].setEnabled(self.i<len(self.notes)-1 and self.stack.currentIndex()==0)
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
 def toggle(self):
  mode=1-self.stack.currentIndex();self.stack.setCurrentIndex(mode)
  for b in self.buttons[2:5]:b.setEnabled(not mode)
  if mode:
   if self.s['channel']:self.watch()
  else:self.stop_player()
  self.refresh();self.save()
 def watch(self):
  raw=self.channel.text().strip();parsed=urlparse(raw if '://' in raw else 'https://'+raw) if '/' in raw else None
  name=parsed.path.strip('/').split('/')[0] if parsed else raw
  if not re.fullmatch(r'[A-Za-z0-9_]{1,25}',name):QMessageBox.warning(self,'Twitch','Enter a channel name or channel URL.');return
  self.s['channel']=name;self.channel.setText(name);self.stop_player();self.player=subprocess.Popen([sys.executable,str(path.parent/'twitch_player_v11.pyw'),f'http://localhost:{server.server_port}/?channel={name}',str(self.x()+36),str(self.y()+65),str(max(400,self.width()-36)),str(max(300,self.height()-65))]);self.status.setText('Edge player opened. Switch to Notes to close it. Press Watch to reopen after minimizing.');self.save()
 def stop_player(self):
  if self.player is not None:
   if self.player.poll() is None:self.player.terminate()
   self.player=None
 def import_notes(self):
  filename,_=QFileDialog.getOpenFileName(self,'Import notes',str(path.parent),'JSON files (*.json)')
  if not filename:return
  try:
   d=json.loads(Path(filename).read_text(encoding='utf-8-sig')); notes=d['notes']
   if not isinstance(notes,list) or not notes or not all(isinstance(n,str) for n in notes):raise ValueError('Invalid notes format')
   idx=max(0,min(int(d.get('index',0)),len(notes)-1))
   if QMessageBox.question(self,'Import notes',f'Replace current notes with {len(notes)} imported notes? A backup will be saved.')!=QMessageBox.Yes:return
   if path.exists():shutil.copy2(path,path.with_name('notes-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json'))
   self.notes=notes;self.i=idx;self.stack.setCurrentIndex(0);self.refresh();self.save()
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
  dlg=QDialog(self);dlg.setStyleSheet('QDialog,QMessageBox,QInputDialog {background:#202020;color:#ffffff;} QLabel {color:#ffffff;background:transparent;} QSpinBox,QLineEdit,QPlainTextEdit,QTextEdit {background:#303030;color:#ffffff;border:1px solid #666;border-radius:3px;padding:4px;selection-background-color:#506b91;selection-color:white;} QPushButton {background:#383838;color:white;border:1px solid #555;padding:6px;} QPushButton:hover {background:#505050;}');dlg.setWindowTitle('Settings');l=QFormLayout(dlg);fields={}
  for k,label,lo,hi,val in [('font','Font size',8,72,self.s['font'])]:
   spin=QSpinBox();spin.setRange(lo,hi);spin.setValue(int(val));l.addRow(label,spin);fields[k]=spin
  upd=QPushButton("Check for Updates");upd.clicked.connect(lambda:self.updater.check(True));l.addRow(upd)
  imp=QPushButton("Import Notes");imp.clicked.connect(self.import_notes);l.addRow(imp)
  trade_button=QPushButton("Install / Setup Chrome Trade Extension");trade_button.clicked.connect(self.install_trade_extension);l.addRow(trade_button)
  macros_button=QPushButton("Chat Macros: icons and keybinds");macros_button.clicked.connect(self.macros.configure);l.addRow(macros_button)
  l.addRow(QLabel('Enable / Disable Features (applies immediately)'));feature_boxes={}
  for key,label in [('notes','Notes'),('twitch','Twitch player'),('campaign','Campaign Guide'),('macros','Chat Macros'),('trade','Live Trade'),('map','Map Timer'),('flipper','Currency Flipper'),('price','Price Checker')]:
   box=QPushButton();box.setCheckable(True);box.setChecked(self.feature(key));box.setText('Enabled' if box.isChecked() else 'Disabled');box.setAutoDefault(False);box.setDefault(False);box.toggled.connect(lambda checked,b=box,k=key:self.preview_feature(k,checked,b));l.addRow(label,box);feature_boxes[key]=box
  imp.setEnabled(self.feature('notes'));trade_button.setEnabled(self.feature('trade'));macros_button.setEnabled(self.feature('macros'))
  b=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);b.accepted.connect(dlg.accept);b.rejected.connect(dlg.reject);l.addRow(b)
  if dlg.exec():self.s['features']={k:b.isChecked() for k,b in feature_boxes.items()};self.apply_features();self.s['font']=fields['font'].value();self.note.setFont(QFont('Segoe UI',self.s['font']));self.save()
 def changeEvent(self,e):
  from PySide6.QtCore import QEvent
  if e.type()==QEvent.WindowStateChange and hasattr(self,'player') and self.isMinimized():self.stop_player()
  super().changeEvent(e)
 def closeEvent(self,e):self.save();self.map_timer and self.map_timer.close();self.trade.alert.close();self.trade.close();self.macros.shutdown();self.stop_player();self.guide.pause_clock();self.guide.hide_guide();self.guide.log_timer.stop();self.guide.update_timer.stop();e.accept();QApplication.quit()
if sys.platform=='win32':
 import ctypes
 ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Yogiz.Poe2.Overlay')
class WindowTransparency(QObject):
 def eventFilter(self,obj,event):
  if event.type()==QEvent.Show and isinstance(obj,QWidget) and obj.isWindow():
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
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();w=Overlay();w.show();price_hotkey=PriceHotkey(w)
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
 game=title.value.strip().lower()=='path of exile 2'
 own=pid.value==os.getpid()
 for widget in app.topLevelWidgets():
  if not widget.isVisible():continue
  hwnd=int(widget.winId());desired=game or own
  if getattr(widget,'_game_topmost',None)!=desired:
   if u.SetWindowPos(hwnd,-1 if desired else -2,0,0,0,0,0x0013):widget._game_topmost=desired
focus_timer=QTimer(app);focus_timer.timeout.connect(sync_game_topmost);focus_timer.start(150);sync_game_topmost()
sys.exit(app.exec())
