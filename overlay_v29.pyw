import sys,json,re,threading,html,subprocess,shutil
from datetime import datetime
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs
from PySide6.QtCore import Qt,QUrl,QTimer
from PySide6.QtGui import QFont,QColor,QIcon,QPixmap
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
  self.guide=Guide();self.macros=Bar(self);self.buttons=[];self.updater=Updater(self);QTimer.singleShot(1800,self.updater.check)
  for symbol,tip,fn in [('↑','Previous note',lambda:self.move_note(-1)),('↓','Next note',lambda:self.move_note(1)),('+','New note',lambda:self.edit(True)),('−','Delete note',self.delete),('✎','Edit note',lambda:self.edit(False)),('▣','Switch Notes / Twitch',self.toggle),('▤','Show / hide campaign (auto updates every 6h)',self.toggle_guide),('💬','Chat macros: clickable icons and keybinds',self.macros.toggle_bar),('⚙','Settings',self.settings),('—','Minimize',self.showMinimized),('×','Close',self.close)]:
   b=QToolButton();b.setText(symbol);b.setToolTip(tip);b.setFixedSize(26,26);b.setFont(QFont('Segoe UI Symbol',11));b.clicked.connect(fn);tools.addWidget(b);self.buttons.append(b)
  tools.addStretch();right=QVBoxLayout();layout.addLayout(right,1);self.header=QLabel();self.header.setCursor(Qt.SizeAllCursor);self.header.mousePressEvent=self.drag_start;self.header.mouseMoveEvent=self.drag_move;self.header.mouseReleaseEvent=lambda e:self.save();right.addWidget(self.header)
  self.stack=QStackedWidget();right.addWidget(self.stack,1);self.note=QPlainTextEdit();self.note.setReadOnly(True);self.note.setFont(QFont('Segoe UI',int(self.s['font'])));self.note.viewport().setAutoFillBackground(False);self.stack.addWidget(self.note)
  self.video=QWidget();v=QVBoxLayout(self.video);v.setContentsMargins(0,0,0,0);r=QHBoxLayout();self.channel=QLineEdit(str(self.s['channel']));self.channel.setPlaceholderText('Twitch channel or URL');r.addWidget(self.channel);go=QPushButton('Watch');go.clicked.connect(self.watch);r.addWidget(go);v.addLayout(r);self.player=None;self.status=QLabel('Watch opens the always-on-top Edge player.');self.status.setWordWrap(True);v.addWidget(self.status,1);self.stack.addWidget(self.video);self.channel.returnPressed.connect(self.watch)
  bottom=QHBoxLayout();bottom.addStretch();grip=QToolButton(self);grip.setText('◢');grip.setFont(QFont('Segoe UI Symbol',8));grip.setFixedSize(12,12);grip.setStyleSheet('QToolButton {background:transparent;color:white;padding:0;border:0;} QToolButton:hover {background:#555;}');grip.setCursor(Qt.SizeFDiagCursor);grip.setToolTip('Drag to resize');grip.mousePressEvent=self.resize_start;grip.mouseMoveEvent=self.resize_drag;grip.mouseReleaseEvent=self.resize_end;bottom.addWidget(grip);right.addLayout(bottom)
  self.setMinimumSize(320,300);self.resize(max(320,int(self.s['width'])),max(300,int(self.s['height'])));self.move(int(self.s['x']),int(self.s['y']));self.refresh()
 def resize_start(self,e):
  if e.button()==Qt.LeftButton:
   self.resize_origin=e.globalPosition().toPoint();self.resize_size=self.size();e.accept()
 def resize_drag(self,e):
  if e.buttons() & Qt.LeftButton and hasattr(self,'resize_origin'):
   delta=e.globalPosition().toPoint()-self.resize_origin;self.resize(max(self.minimumWidth(),self.resize_size.width()+delta.x()),max(self.minimumHeight(),self.resize_size.height()+delta.y()));e.accept()
 def resize_end(self,e):
  if hasattr(self,'resize_origin'):del self.resize_origin;self.save()
  e.accept()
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
  dlg=QDialog(self);dlg.setStyleSheet('QDialog,QMessageBox,QInputDialog {background:#202020;color:#ffffff;} QLabel {color:#ffffff;background:transparent;} QSpinBox,QLineEdit,QPlainTextEdit,QTextEdit {background:#303030;color:#ffffff;border:1px solid #666;border-radius:3px;padding:4px;selection-background-color:#506b91;selection-color:white;} QPushButton {background:#383838;color:white;border:1px solid #555;padding:6px;} QPushButton:hover {background:#505050;}');dlg.setWindowTitle('New note' if new else 'Edit note');dlg.resize(550,380);l=QVBoxLayout(dlg);editor=QPlainTextEdit('' if new else self.notes[self.i]);l.addWidget(editor);b=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);b.accepted.connect(dlg.accept);b.rejected.connect(dlg.reject);l.addWidget(b)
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
 def settings(self):
  dlg=QDialog(self);dlg.setStyleSheet('QDialog,QMessageBox,QInputDialog {background:#202020;color:#ffffff;} QLabel {color:#ffffff;background:transparent;} QSpinBox,QLineEdit,QPlainTextEdit,QTextEdit {background:#303030;color:#ffffff;border:1px solid #666;border-radius:3px;padding:4px;selection-background-color:#506b91;selection-color:white;} QPushButton {background:#383838;color:white;border:1px solid #555;padding:6px;} QPushButton:hover {background:#505050;}');dlg.setWindowTitle('Settings');l=QFormLayout(dlg);fields={}
  for k,label,lo,hi,val in [('font','Font size',8,72,self.s['font']),('width','Width',320,7680,self.width()),('height','Height',300,4320,self.height())]:
   spin=QSpinBox();spin.setRange(lo,hi);spin.setValue(int(val));l.addRow(label,spin);fields[k]=spin
  upd=QPushButton("Check for Updates");upd.clicked.connect(lambda:self.updater.check(True));l.addRow(upd)
  imp=QPushButton("Import Notes");imp.clicked.connect(self.import_notes);l.addRow(imp)
  trade_button=QPushButton("Install / Setup Chrome Trade Extension");trade_button.clicked.connect(self.install_trade_extension);l.addRow(trade_button)
  macros_button=QPushButton("Chat Macros: icons and keybinds");macros_button.clicked.connect(self.macros.configure);l.addRow(macros_button)
  b=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);b.accepted.connect(dlg.accept);b.rejected.connect(dlg.reject);l.addRow(b)
  if dlg.exec():self.s['font']=fields['font'].value();self.note.setFont(QFont('Segoe UI',self.s['font']));self.resize(fields['width'].value(),fields['height'].value());self.save()
 def changeEvent(self,e):
  from PySide6.QtCore import QEvent
  if e.type()==QEvent.WindowStateChange and hasattr(self,'player') and self.isMinimized():self.stop_player()
  super().changeEvent(e)
 def closeEvent(self,e):self.save();self.macros.shutdown();self.stop_player();self.guide.pause_clock();self.guide.hide_guide();self.guide.log_timer.stop();self.guide.update_timer.stop();e.accept();QApplication.quit()
if sys.platform=='win32':
 import ctypes
 ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Yogiz.Poe2.Overlay')
app=QApplication(sys.argv)
app.setFont(QFont("Segoe UI",8))
# Use the original game icon extracted by the launcher, or a user supplied ICO.
icon_path=path.parent/'poe2.ico'
if icon_path.exists(): app.setWindowIcon(QIcon(str(icon_path)))
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start();w=Overlay();w.show();sys.exit(app.exec())
