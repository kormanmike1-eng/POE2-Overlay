import hashlib,json,re,subprocess,tempfile,urllib.request
from pathlib import Path
from PySide6.QtCore import QObject,Signal,QTimer
from PySide6.QtWidgets import QMessageBox
import threading
VERSION=149
REPO='kormanmike1-eng/POE2-Overlay'
class Updater(QObject):
    result=Signal(object,bool)
    installed=Signal(object)
    def __init__(self,parent):
        super().__init__(parent);self.parent=parent;self.busy=False;self.result.connect(self.done);self.installed.connect(self.finish_install);self.available=None;self.prompted=None;self.hourly=QTimer(self);self.hourly.timeout.connect(self.check);self.hourly.start(3600000)
        QTimer.singleShot(2000,self.check)
    def check(self,manual=False):
        if self.busy:return
        self.busy=True
        def work():
            try:
                req=urllib.request.Request('https://api.github.com/repos/'+REPO+'/releases/latest',headers={'User-Agent':'YogizOverlay'})
                with urllib.request.urlopen(req,timeout=15) as r:d=json.load(r)
                m=re.fullmatch(r'v(\d+)',d['tag_name']);n=int(m[1]) if m else 0
                a=next((a for a in d['assets'] if a['name']==f'YogizPoe2Overlay_Setup_v{n}.exe'),None)
                self.result.emit((n,a),manual)
            except Exception as e:self.result.emit(e,manual)
        threading.Thread(target=work,daemon=True).start()
    def done(self,value,manual):
        self.busy=False
        if isinstance(value,Exception):
            QMessageBox.warning(self.parent,'Update check failed',str(value))
            return
        n,a=value
        if n<=VERSION or not a:
            if manual:QMessageBox.information(self.parent,'Updates','No newer installer available.')
            return
        self.available=n
        if not manual and self.prompted==n:
            return
        self.prompted=n
        self.busy=True
        def download():
            try:
                digest=a.get('digest','') or ''
                if not re.fullmatch(r'sha256:[0-9a-f]{64}',digest):raise ValueError('Release is missing a verified SHA-256 digest.')
                url=a['browser_download_url'];expected=f'https://github.com/{REPO}/releases/download/v{n}/{a["name"]}'
                if url!=expected:raise ValueError('Unexpected download URL.')
                dest=Path(tempfile.mkdtemp(prefix='YogizUpdate-'))/a['name']
                h=hashlib.sha256()
                with urllib.request.urlopen(url,timeout=60) as r,dest.open('wb') as f:
                    while chunk:=r.read(65536):h.update(chunk);f.write(chunk)
                if h.hexdigest()!=digest[7:]:raise ValueError('Download verification failed.')
                self.installed.emit(dest)
            except Exception as e:self.installed.emit(e)

        threading.Thread(target=download,daemon=True).start()
    def finish_install(self,value):
        self.busy=False
        if isinstance(value,Exception):
            self.prompted=None
            QMessageBox.warning(self.parent,'Update failed',str(value))
            return
        try:
            subprocess.Popen([str(value)],close_fds=True)
            self.parent.close()
        except Exception as e:
            self.prompted=None
            QMessageBox.warning(self.parent,'Update failed',str(e))
