import json,time,urllib.request,urllib.parse,threading
from fractions import Fraction
from math import lcm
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
        row.addWidget(QLabel('Min ROI %'));self.minimum=QSpinBox();self.minimum.setRange(0,1000000);self.minimum.setValue(2);row.addWidget(self.minimum)
        self.sort=QComboBox();self.sort.addItems(['ROI','Profit (same currency)','Volume']);row.addWidget(self.sort)
        self.status=QLabel('POE2Scout: waiting');self.status.setWordWrap(True);l.addWidget(self.status)
        self.rates=QLabel();self.rates.setWordWrap(True);l.addWidget(self.rates)
        self.tree=QTreeWidget();self.tree.setWordWrap(True);self.tree.setHeaderLabels(['Historical leads (not trades)','Historical signal','Live result','Historical volume']);l.addWidget(self.tree)
        warning=QLabel('Historical leads only. Double-click a route to check independent live quotes at Ange. Never trade based on historical prices.');warning.setWordWrap(True);l.addWidget(warning)
        griprow=QHBoxLayout();griprow.addStretch();griprow.addWidget(ResizeArrow(self));l.addLayout(griprow)
        self.tree.itemDoubleClicked.connect(self.verify_route);self.loaded.connect(self.accept_data);self.refresh.clicked.connect(self.fetch)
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
            route=r['route']
            if route[0]!=route[-1]:continue
            item=QTreeWidgetItem([' → '.join(map(name,route)),f"{r['roi']:.1f}%",'Unverified',str(r['volume'])])
            item.setData(0,Qt.UserRole,list(route));self.tree.addTopLevelItem(item)
        if not self.tree.topLevelItemCount():self.tree.addTopLevelItem(QTreeWidgetItem(['No historical leads matching filters']))

    def verify_route(self,item,column):
        route=item.data(0,Qt.UserRole)
        if not route:return
        dlg=QDialog(self);dlg.setWindowTitle('Verify live exchange quotes')
        layout=QVBoxLayout(dlg)
        layout.addWidget(QLabel('Enter independent current offers from Ange. Stock is the amount you can receive at this exact ratio.'))
        fields=[]
        for a,b in zip(route,route[1:]):
            layout.addWidget(QLabel(f'Pay {name(a)} → Receive {name(b)}'))
            row=QHBoxLayout();layout.addLayout(row)
            group=[]
            for label in ('Pay','Receive','Available stock','Gold per order'):
                row.addWidget(QLabel(label));field=QSpinBox();field.setRange(0,1000000000);row.addWidget(field);group.append(field)
            fields.append(group)
        result=QLabel('Not verified');result.setWordWrap(True);layout.addWidget(result)
        def calculate():
            quotes=[tuple(field.value() for field in group) for group in fields]
            if any(min(p,q,stock,gold)<=0 for p,q,stock,gold in quotes):
                result.setText('Enter all live quantities, stock and gold fees.');return
            # Determine the smallest complete cycle with no intermediate leftovers.
            ratios=[Fraction(1)]
            for p,q,stock,gold in quotes:ratios.append(ratios[-1]*Fraction(q,p))
            orders=[ratios[i]/quotes[i][0] for i in range(len(quotes))]
            cost=lcm(*(x.denominator for x in orders))
            counts=[int(x*cost) for x in orders]
            if any(n*q>stock for n,(p,q,stock,gold) in zip(counts,quotes)):
                result.setText('Insufficient stock for a complete cycle. Do not trade.');return
            back=counts[-1]*quotes[-1][1];profit=back-cost
            gold=sum(n*q[3] for n,q in zip(counts,quotes))
            steps=' | '.join(f'{n*p} {name(a)} → {n*q} {name(b)}' for n,(p,q,_,_),a,b in zip(counts,quotes,route,route[1:]))
            result.setText(f'{steps}\nCost: {cost}; return: {back}; profit: {profit:+d} {name(route[0])}; gold: {gold:,}. '+('Positive estimate; recheck all offers before trading.' if profit>0 else 'No profit. Do not trade.'))
        button=QPushButton('Calculate live quote estimate');button.clicked.connect(calculate);layout.addWidget(button)
        dlg.exec()
