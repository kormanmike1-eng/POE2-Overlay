import json,time,urllib.request,urllib.parse,threading
from fractions import Fraction
from math import lcm, isfinite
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
        row.addWidget(QLabel('Budget'));self.budget=QSpinBox();self.budget.setRange(1,1000000);self.budget.setValue(10);row.addWidget(self.budget)
        row.addWidget(QLabel('Min ROI %'));self.minimum=QSpinBox();self.minimum.setRange(0,1000000);self.minimum.setValue(2);row.addWidget(self.minimum)
        self.sort=QComboBox();self.sort.addItems(['ROI','Profit (same currency)','Volume']);row.addWidget(self.sort)
        self.status=QLabel('POE2Scout: waiting');self.status.setWordWrap(True);l.addWidget(self.status)
        self.rates=QLabel();self.rates.setWordWrap(True);l.addWidget(self.rates)
        self.tree=QTreeWidget();self.tree.setWordWrap(True);self.tree.setHeaderLabels(['Estimated cycle (not live)','Buffered ROI','Estimated profit','Hourly liquidity']);l.addWidget(self.tree)
        warning=QLabel('Online historical estimates only. 10% adverse price allowance per leg; no live stock or gold quotes. Gold costs unknown. Verify before trading.');warning.setWordWrap(True);l.addWidget(warning)
        griprow=QHBoxLayout();griprow.addStretch();griprow.addWidget(ResizeArrow(self));l.addLayout(griprow)
        self.loaded.connect(self.accept_data);self.refresh.clicked.connect(self.fetch)
        for control in (self.league,self.currency,self.sort):control.currentIndexChanged.connect(self.calculate)
        for control in (self.minimum,self.budget):control.valueChanged.connect(self.calculate)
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
                chosen=selected if selected in leagues else next((x for x in leagues if x!='Standard' and not any(t in x.lower() for t in ('hardcore','ssf'))),leagues[0])
                url=base+'/'+urllib.parse.quote(chosen,safe='')
                pairs=get(url+'/SnapshotPairs')
                if not isinstance(pairs,list) or not scout_graph(pairs):raise ValueError('No liquid market pairs')
                ninja=get('https://poe.ninja/poe2/api/economy/exchange/current/overview?'+urllib.parse.urlencode({'league':chosen,'type':'Currency'}))
                data={'pairs':pairs,'league':chosen,'leagues':leagues,'fetched':time.time(),'ninja':ninja}
                tmp=CACHE.with_suffix('.tmp');tmp.write_text(json.dumps(data));tmp.replace(CACHE)
                self.loaded.emit(data,'POE2Scout: hourly pair estimates')
            except Exception as exc:self.loaded.emit({},'POE2Scout unavailable: '+str(exc))
        threading.Thread(target=worker,daemon=True).start()
    def accept_data(self,data,status):
        self.busy=False;self.refresh.setEnabled(True)
        if not data:self.snapshot={}
        if data:
            self.snapshot=data
            selected=self.league.currentText() or self.settings.get('league','Forbidden Rites')
            leagues=data['leagues']
            self.league.blockSignals(True);self.league.clear();self.league.addItems(leagues)
            default=next((x for x in leagues if x!='Standard' and not any(t in x.lower() for t in ('hardcore','ssf'))),leagues[0] if leagues else '')
            self.league.setCurrentIndex(leagues.index(selected) if selected in leagues else leagues.index(data['league']));self.league.blockSignals(False)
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
        self.tree.clear()
        if time.time()-self.snapshot.get('fetched',0)>3600:
            self.tree.addTopLevelItem(QTreeWidgetItem(['Snapshot expired; refresh required']));return
        ninja=self.snapshot.get('ninja',{})
        core=ninja.get('core',{})
        names={x.get('id'):x.get('name','').casefold() for x in core.get('items',[]) if isinstance(x,dict)}
        values={names.get(x.get('id')):x.get('primaryValue') for x in ninja.get('lines',[]) if isinstance(x,dict)}
        if core.get('primary') in names:values[names[core['primary']]]=1
        rows=[]
        for a in starts:
            for (x,b),edge in edges.items():
                if x!=a or b in BASE:continue
                for c in BASE:
                    if c==a or (b,c) not in edges or (c,a) not in edges:continue
                    route=(a,b,c,a);legs=[edges[u,v] for u,v in zip(route,route[1:])]
                    # Independent reference prices are a sanity check, not live bids.
                    try:
                        ref=[float(values[name(k).casefold()]) for k in route]
                        if any(not isfinite(v) or v<=0 for v in ref):continue
                    except (KeyError,TypeError,ValueError):continue
                    if any(not .75<=float(e[0])/(ref[j]/ref[j+1])<=1.25 for j,e in enumerate(legs)):continue
                    qty=self.budget.value();steps=[]
                    for rate,volume,outvolume in legs:
                        received=int(qty*rate*Fraction(9,10))
                        if qty>volume//20 or received>outvolume//20 or received<=0:break
                        steps.append((qty,received));qty=received
                    if len(steps)!=3:continue
                    profit=qty-self.budget.value();roi=100*profit/self.budget.value()
                    if profit<=0 or roi<self.minimum.value():continue
                    rows.append((roi,profit,min(e[1] for e in legs),route,steps))
        rows.sort(key=lambda r:r[2] if self.sort.currentIndex()==2 else r[1] if self.sort.currentIndex()==1 and len(starts)==1 else r[0],reverse=True)
        for roi,profit,volume,route,steps in rows[:10]:
            label=' | '.join(f'{p} {name(a)} → {q} {name(b)}' for (p,q),a,b in zip(steps,route,route[1:]))
            self.tree.addTopLevelItem(QTreeWidgetItem([label,f'{roi:.1f}%',f'{profit} {name(route[0])}',str(volume)]))
        if not rows:self.tree.addTopLevelItem(QTreeWidgetItem(['No opportunities pass conservative online filters']))
