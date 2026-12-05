import json,time,urllib.request,urllib.parse,threading
from fractions import Fraction
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,Signal
from PySide6.QtWidgets import *
from currency_engine import BASE, NAMES, scan

def scout_graph(pairs):
    edges={}
    aliases=dict(zip(('divine','exalted','chaos'),BASE))
    for p in pairs:
        try:
            a,b=p['CurrencyOne'],p['CurrencyTwo']
            x,y=aliases.get(a['ApiId'],a['ApiId']),aliases.get(b['ApiId'],b['ApiId'])
            u,v=p['CurrencyOneData'],p['CurrencyTwoData']
            m,n=int(u['VolumeTraded']),int(v['VolumeTraded'])
            if min(m,n)<10 or min(float(u['StockValue']),float(v['StockValue']))<=0:continue
            NAMES[x]=a.get('Text') or x;NAMES[y]=b.get('Text') or y
            edges[x,y]=(Fraction(n,m),m,n);edges[y,x]=(Fraction(m,n),n,m)
        except (KeyError,TypeError,ValueError,OverflowError):continue
    return edges

def name(key):return NAMES.get(key,key)

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'currency_scout_snapshot.json'
SETTINGS=ROOT/'currency_settings.json'
class ResizeArrow(QLabel):
    def __init__(self, target):
        super().__init__('↘',target)
        self.target=target
        self.setFixedSize(32,32)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.SizeFDiagCursor)
        self.setToolTip('Drag to resize')
        self.setStyleSheet('background:#333;color:white;font-size:22px;border:1px solid #888;border-radius:4px')
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.origin=event.globalPosition().toPoint()
            self.initial=self.target.size()
            event.accept()
    def mouseMoveEvent(self,event):
        if event.buttons() & Qt.LeftButton and hasattr(self,'origin'):
            delta=event.globalPosition().toPoint()-self.origin
            self.target.resize(self.initial.width()+delta.x(),self.initial.height()+delta.y())
            event.accept()
class CurrencyFlipper(QWidget):
    loaded=Signal(object,str)
    def __init__(self,titlebar):
        super().__init__(None,Qt.Tool|Qt.WindowStaysOnTopHint|Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle('Yogiz POE2 Overlay | Currency Flipper')
        self.setStyleSheet('QWidget{color:white;background:transparent} QPushButton,QComboBox,QSpinBox,QTreeWidget{background:#252525;color:white} QHeaderView::section{background:#333;color:white}')
        self.setMinimumSize(480,300);self.resize(1440,880);self.snapshot={};self.busy=False;self.last_request=0
        try:self.settings=json.loads(SETTINGS.read_text())
        except Exception:self.settings={}
        l=QVBoxLayout(self);l.addWidget(titlebar(self,'Yogiz POE2 Overlay | Currency Flipper'))
        row=QHBoxLayout();l.addLayout(row)
        self.league=QComboBox();row.addWidget(self.league)
        self.refresh=QPushButton('Refresh');row.addWidget(self.refresh)
        self.auto=QCheckBox('Auto refresh');self.auto.setChecked(True);row.addWidget(self.auto)
        row=QHBoxLayout();l.addLayout(row)
        self.currency=QComboBox();self.currency.addItems(['All','Divine','Exalted','Chaos']);row.addWidget(self.currency)
        row.addWidget(QLabel('Automatic trade size'))
        row.addWidget(QLabel('Min ROI %'));self.minimum=QSpinBox();self.minimum.setRange(0,1000000);self.minimum.setValue(50);row.addWidget(self.minimum)
        self.sort=QComboBox();self.sort.addItems(['ROI','Profit (same currency)','Volume']);row.addWidget(self.sort)
        self.status=QLabel('POE2Scout: waiting');self.status.setWordWrap(True);l.addWidget(self.status)
        self.rates=QLabel();self.rates.setWordWrap(True);l.addWidget(self.rates)
        self.tree=QTreeWidget();self.tree.setWordWrap(True);self.tree.setHeaderLabels(['Estimated trade opportunities','Est. ROI','Est. profit','Volume']);l.addWidget(self.tree)
        warning=QLabel('Historical estimates, not live offers. Verify both directions at Ange. Minimum historical volume: 10 units on each side.');warning.setWordWrap(True);l.addWidget(warning)
        griprow=QHBoxLayout();griprow.addStretch();griprow.addWidget(ResizeArrow(self));l.addLayout(griprow)
        self.loaded.connect(self.accept_data);self.refresh.clicked.connect(self.fetch)
        for control in (self.league,self.currency,self.sort):control.currentIndexChanged.connect(self.calculate)
        for control in (self.minimum,):control.valueChanged.connect(self.calculate)
        self.timer=QTimer(self);self.timer.timeout.connect(lambda:self.fetch() if self.auto.isChecked() else None);self.timer.start(300000)
        try:self.accept_data(json.loads(CACHE.read_text()),'Cached POE2Scout snapshot')
        except Exception:pass
        self.fetch()
    def fetch(self):
        if self.busy or time.time()-self.last_request<300:return
        self.busy=True;self.last_request=time.time();self.refresh.setEnabled(False)
        selected=self.league.currentText() or self.settings.get('league','Forbidden Rites')
        def worker():
            try:
                def get(url):
                    req=urllib.request.Request(url,headers={'User-Agent':'Yogiz POE2 Overlay/1.0','Accept':'application/json'})
                    with urllib.request.urlopen(req,timeout=25) as f:return json.load(f)
                base='https://api.poe2scout.com/poe2/Leagues'
                leagues=[x['Value'] for x in get(base)]
                if selected not in leagues:raise ValueError('Select an available league')
                url=base+'/'+urllib.parse.quote(selected,safe='')
                pairs=get(url+'/SnapshotPairs')
                if not isinstance(pairs,list) or not scout_graph(pairs):raise ValueError('No liquid market pairs')
                data={'pairs':pairs,'league':selected,'leagues':leagues,'fetched':time.time()}
                tmp=CACHE.with_suffix('.tmp');tmp.write_text(json.dumps(data));tmp.replace(CACHE)
                self.loaded.emit(data,'POE2Scout: hourly pair estimates')
            except Exception as exc:self.loaded.emit({},'POE2Scout unavailable: '+str(exc))
        threading.Thread(target=worker,daemon=True).start()
    def accept_data(self,data,status):
        self.busy=False;self.refresh.setEnabled(True)
        if data:
            self.snapshot=data
            selected=self.league.currentText() or self.settings.get('league','Forbidden Rites')
            leagues=data['leagues']
            self.league.blockSignals(True);self.league.clear();self.league.addItems(leagues)
            default=next((x for x in leagues if x!='Standard' and not any(t in x.lower() for t in ('hardcore','ssf'))),leagues[0] if leagues else '')
            self.league.setCurrentIndex(leagues.index(selected) if selected in leagues else -1);self.league.blockSignals(False)
        self.status.setText(status+(' | fetched '+time.strftime('%H:%M UTC',time.gmtime(self.snapshot['fetched'])) if 'fetched' in self.snapshot else '')+(' | '+time.strftime('%Y-%m-%d %H:%M UTC',time.gmtime(self.snapshot['hour'])) if 'hour' in self.snapshot else ''))
        self.calculate()
    def calculate(self,*_):
        league=self.league.currentText()
        if not league:
            self.tree.clear();self.rates.clear();return
        self.settings['league']=league
        try:SETTINGS.write_text(json.dumps(self.settings))
        except OSError:pass
        edges=scout_graph(self.snapshot.get('pairs',[])) if self.snapshot.get('league')==league else {}
        if not edges:
            self.tree.clear();self.rates.clear();return
        self.rates.setText(' | '.join(name(a)+' = '+(format(float(edges[a,b][0]),'.3g') if (a,b) in edges else 'N/A')+' '+name(b) for a,b in ((BASE[0],BASE[1]),(BASE[0],BASE[2]),(BASE[1],BASE[2]))))
        starts=BASE if self.currency.currentIndex()==0 else (BASE[self.currency.currentIndex()-1],)
        # Aggregate historical volume cannot establish executable directional prices.
        rows=scan({k:v for k,v in edges.items() if min(v[1],v[2])>=10},None,self.minimum.value(),starts)
        if self.sort.currentIndex()==1 and len(starts)==1:rows.sort(key=lambda r:r['profit'] if r['route'][-1]==starts[0] else 0,reverse=True)
        elif self.sort.currentIndex()==2:rows.sort(key=lambda r:r['volume'],reverse=True)
        self.tree.clear()
        for r in rows[:10]:
            route=r['route'];label=' | '.join(f'Pay {c} {name(a)} → Receive {q} {name(b)}' for a,c,b,q in r['steps'])
            item=QTreeWidgetItem([label,f"{r['roi']:.1f}%",f"{r['profit']:.2f} {name(route[-1])}",str(r['volume'])]);self.tree.addTopLevelItem(item)
            item.setExpanded(True)
            for a,c,b,q in r['steps']:item.addChild(QTreeWidgetItem([f'Pay {c} {name(a)}; receive {q} {name(b)}']))
            item.addChild(QTreeWidgetItem(['Low confidence: historical averages; no directional quote']))
            item.setExpanded(True)
        if not rows:self.tree.addTopLevelItem(QTreeWidgetItem(['No historical opportunities matching filters']))
