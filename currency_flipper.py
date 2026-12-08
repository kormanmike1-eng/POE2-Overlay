"""Online-only POE2 currency research: official completed GGG exchange hours.

Not live executable quotes. Currency profit excludes gold fees.
"""
import json
import threading
import time
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import *
from currency_engine import BASE_NAMES, screen, scout_names, reference_rates, validate_reference_routes, research_cycles, build_books

ROOT = Path(__file__).resolve().parent
SETTINGS = ROOT / "currency_settings.json"
SCOUT = "https://api.poe2scout.com/poe2/Leagues"
GGG = "https://web.poecdn.com/api/currency-exchange/poe2/"


def get_json(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Yogiz POE2 Overlay / Currency Research",
        "Accept": "application/json", "Cache-Control": "no-cache",
    })
    with urllib.request.urlopen(request, timeout=20) as response:
        if "json" not in response.headers.get("Content-Type", "").lower():
            raise ValueError("Market source returned non-JSON data")
        return json.load(response)


def choose_league(leagues, saved):
    names = [x["Value"] for x in leagues if isinstance(x, dict) and x.get("Value")]
    if saved in names:
        return saved
    for league in leagues:
        if not isinstance(league, dict) or not league.get("IsCurrent"):
            continue
        name = league.get("Value", "")
        if name and name.lower() not in ("standard", "hardcore") and not (
            name.lower().startswith("hc ") or "hardcore" in name.lower()
            or "ssf" in name.lower()
        ):
            return name
    return next((n for n in names if n.lower() not in ("standard", "hardcore")),
                names[0] if names else "")


class CurrencyFlipper(QWidget):
    fetched = Signal(object, str)

    def __init__(self, titlebar):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Yogiz POE2 Overlay | Currency Flipper")
        self.setMinimumSize(540, 400)
        self.resize(1000, 650)
        self.setStyleSheet(
            "QWidget{color:white;background:transparent}"
            "QPushButton,QComboBox,QSpinBox,QTreeWidget{background:#252525;"
            "color:white;border:1px solid #555;padding:5px}"
            "QHeaderView::section{background:#333;color:white;padding:5px}"
        )
        try:
            self.settings = json.loads(SETTINGS.read_text())
            if not isinstance(self.settings, dict):
                self.settings = {}
        except (OSError, ValueError):
            self.settings = {}
        self.data = {}
        self.busy = False
        main = QVBoxLayout(self)
        main.addWidget(titlebar(self, "Yogiz POE2 Overlay | Currency Flipper"))
        top = QHBoxLayout()
        main.addLayout(top)
        self.league = QComboBox()
        self.league.addItem("Loading leagues...")
        top.addWidget(QLabel("League"))
        top.addWidget(self.league, 1)
        self.refresh = QPushButton("Refresh")
        top.addWidget(self.refresh)
        self.auto = QCheckBox("Auto refresh")
        self.auto.setChecked(True)
        top.addWidget(self.auto)
        controls = QHBoxLayout()
        main.addLayout(controls)
        self.currency = QComboBox()
        for identifier, name in BASE_NAMES.items():
            self.currency.addItem(name, identifier)
        controls.addWidget(QLabel("Start"))
        controls.addWidget(self.currency)
        self.budget = QSpinBox()
        self.budget.setRange(1, 1000000)
        try: self.budget.setValue(int(self.settings.get("currency_budget", 10)))
        except (TypeError, ValueError): self.budget.setValue(10)
        controls.addWidget(QLabel("Max spend"))
        controls.addWidget(self.budget)
        self.minimum = QSpinBox()
        self.minimum.setRange(1, 30)
        self.minimum.setSuffix("%")
        try: self.minimum.setValue(int(self.settings.get("currency_min_roi", 3)))
        except (TypeError, ValueError): self.minimum.setValue(3)
        controls.addWidget(QLabel("Minimum buffered ROI"))
        controls.addWidget(self.minimum)
        self.average_mode = QCheckBox("Show average-price leads")
        self.average_mode.setChecked(True)
        main.addWidget(self.average_mode)
        self.status = QLabel("Fetching official completed hourly exchange history...")
        self.status.setWordWrap(True)
        main.addWidget(self.status)
        self.rates = QLabel("Waiting for official base currency prices...")
        self.rates.setWordWrap(True)
        main.addWidget(self.rates)
        self.tree = QTreeWidget()
        self.tree.setWordWrap(True)
        self.tree.setColumnWidth(0, 560)
        self.tree.setHeaderLabels([
            "Historical route (not live)", "Estimated ROI",
            "Estimated gain before gold", "Hourly item volume",
        ])
        self.tabs = QTabWidget()
        self.tabs.addTab(self.tree, "Arbitrage")
        self.research = QTreeWidget()
        self.research.setHeaderLabels(["Historical price disagreement", "Gross ROI", "Budget result"])
        self.research.setColumnWidth(0, 500)
        self.tabs.addTab(self.research, "Research leads")
        self.market = QTreeWidget()
        self.market.setHeaderLabels(["Market", "Hourly average", "Traded units"])
        self.tabs.addTab(self.market, "Market")
        spread = QWidget()
        form = QVBoxLayout(spread)
        note = QLabel("Enter current in-game buy and sell order quotes. Hourly averages cannot establish a real bid/ask spread.")
        note.setWordWrap(True)
        form.addWidget(note)
        self.spread_item = QLineEdit()
        self.spread_item.setPlaceholderText("Currency item name")
        form.addWidget(self.spread_item)
        self.spread_fields = []
        for label in ("Buy: currency paid", "Buy: items received", "Sell: items paid", "Sell: currency received", "Buy stock (items)", "Sell demand (items)"):
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            field = QSpinBox()
            field.setRange(0, 1000000000)
            row.addWidget(field)
            form.addLayout(row)
            self.spread_fields.append(field)
            field.valueChanged.connect(self.calculate_spread)
        self.spread_result = QLabel("Enter both quotes and available quantities.")
        self.spread_result.setWordWrap(True)
        form.addWidget(self.spread_result)
        form.addStretch()
        self.tabs.addTab(spread, "Buy/Sell Spread")
        self.budget.valueChanged.connect(self.calculate_spread)
        self.currency.currentIndexChanged.connect(self.calculate_spread)
        main.addWidget(self.tabs, 1)
        warning = QLabel(
            "NOT LIVE QUOTES. GGG publishes completed hours, so prices and stock "
            "may have changed. Gold fees are NOT included. Verify all three legs "
            "in the in-game exchange before spending any currency."
        )
        warning.setWordWrap(True)
        main.addWidget(warning)
        self.fetched.connect(self.accept_data)
        self.refresh.clicked.connect(self.fetch)
        self.league.currentIndexChanged.connect(self.change_league)
        self.currency.currentIndexChanged.connect(self.calculate)
        self.budget.valueChanged.connect(self.calculate)
        self.minimum.valueChanged.connect(self.calculate)
        self.average_mode.toggled.connect(self.calculate)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.fetch() if self.auto.isChecked() else None)
        self.timer.start(3600000)
        QTimer.singleShot(0, self.fetch)

    def calculate_spread(self, *_):
        from math import gcd
        buy, received, sold, revenue, stock, demand = [f.value() for f in self.spread_fields]
        if not all((buy, received, sold, revenue, stock, demand)):
            self.spread_result.setText("Enter both quotes and available quantities.")
            return
        lot = received * sold // gcd(received, sold)
        cost = lot // received * buy
        proceeds = lot // sold * revenue
        batches = min(self.budget.value() // cost, stock // lot, demand // lot)
        profit = proceeds - cost
        roi = 100 * profit / cost
        name = self.currency.currentText()
        self.spread_result.setText(
            f"Buy {lot} items for {cost} {name}; sell for {proceeds} {name}.\n"
            f"Gross ROI: {roi:.2f}% | Profit per lot: {profit:+d} {name}\n"
            f"Affordable lots: {batches} | Total spend: {batches * cost} {name}\n"
            f"Estimated total profit: {batches * profit:+d} {name}\n"
            "Manual quotes only. Gold fees excluded; verify current orders before trading."
        )

    def save(self):
        self.settings["currency_budget"] = self.budget.value()
        self.settings["currency_min_roi"] = self.minimum.value()
        try:
            temp = SETTINGS.with_suffix(".tmp")
            temp.write_text(json.dumps(self.settings))
            temp.replace(SETTINGS)
        except OSError:
            pass

    def change_league(self, *_):
        selected = self.league.currentText()
        if selected and selected != "Loading leagues..." and selected != self.data.get("league"):
            self.settings["league"] = selected
            self.save()
            if not self.busy:
                self.fetch()
        else:
            self.calculate()

    def fetch(self):
        if self.busy:
            return
        self.busy = True
        self.refresh.setEnabled(False)
        selected = self.league.currentText()
        preferred = selected if selected != "Loading leagues..." else self.settings.get("league", "")
        self.status.setText("Fetching GGG hourly market data...")

        def worker():
            try:
                leagues = get_json(SCOUT)
                if not isinstance(leagues, list) or not leagues:
                    raise ValueError("League list unavailable")
                league = choose_league(leagues, preferred)
                if not league:
                    raise ValueError("No available league")
                hour = int(time.time() // 3600 * 3600) - 3600
                markets = []
                matched_hour = None
                for _ in range(4):
                    try:
                        digest = get_json(GGG + str(hour))
                    except urllib.error.HTTPError as exc:
                        if exc.code == 404:
                            hour -= 3600
                            continue
                        raise
                    if not isinstance(digest, dict) or not isinstance(digest.get("markets"), list):
                        raise ValueError("GGG exchange format changed")
                    markets = [m for m in digest["markets"]
                               if isinstance(m, dict) and m.get("league") == league]
                    if markets:
                        matched_hour = hour
                        break
                    hour -= 3600
                if not markets:
                    raise ValueError("No recent official market history for selected league")
                pairs = get_json(SCOUT + "/" + urllib.parse.quote(league, safe="") + "/SnapshotPairs")
                if not isinstance(pairs, list):
                    raise ValueError("POE2Scout currency metadata unavailable")
                names = scout_names(pairs)
                if len(names) < 10:
                    raise ValueError("Insufficient currency names for official markets")
                prices = {}
                try:
                    cache = get_json("https://github.com/kormanmike1-eng/POE2-Overlay/releases/download/currency-reference/ninja-reference.json")
                    if 0 <= time.time() - cache["timestamp"] <= 10800:
                        prices = cache["leagues"].get(league, {})
                except Exception:
                    pass
                self.fetched.emit({
                    "league": league, "leagues": leagues, "names": names,
                    "markets": markets, "hour": matched_hour, "prices": prices,
                }, "Official GGG exchange history; POE2Scout item names")
            except Exception as error:
                self.fetched.emit({}, "Market data unavailable: " + str(error))

        threading.Thread(target=worker, daemon=True).start()

    def accept_data(self, data, message):
        self.busy = False
        self.refresh.setEnabled(True)
        self.data = data or {}
        if data:
            leagues = [x["Value"] for x in data["leagues"]
                       if isinstance(x, dict) and x.get("Value")]
            self.league.blockSignals(True)
            self.league.clear()
            self.league.addItems(leagues)
            self.league.setCurrentIndex(leagues.index(data["league"]))
            self.league.blockSignals(False)
            self.settings["league"] = data["league"]
            self.save()
            stamp = datetime.fromtimestamp(data["hour"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            hours = (time.time() - data["hour"]) / 3600
            self.status.setText(
                f'{message}; {stamp} ({hours:.1f}h old); '
                f'{len(data["markets"])} books.'
            )
        else:
            self.status.setText(message)
        self.calculate()

    def calculate(self, *_):
        self.save()
        self.tree.clear()
        self.research.clear()
        self.market.clear()
        data = self.data
        if not data:
            self.rates.setText("Official price references unavailable")
            self.tree.addTopLevelItem(QTreeWidgetItem(["No official data available"]))
            return
        if self.league.currentText() != data.get("league"):
            self.tree.addTopLevelItem(QTreeWidgetItem(["Refreshing selected league..."]))
            return
        if time.time() - data["hour"] > 4 * 3600 or time.time() < data["hour"]:
            self.rates.setText("Market data expired")
            self.tree.addTopLevelItem(QTreeWidgetItem(["Historical exchange data is stale"]))
            return
        for book in build_books(data["markets"], data["league"]).values():
            a, b = book.pair
            if a in data["names"] and b in data["names"]:
                self.market.addTopLevelItem(QTreeWidgetItem([
                    data["names"][a] + " → " + data["names"][b],
                    f'{book.volume[b]/book.volume[a]:.5g}',
                    f'{book.volume[a]} / {book.volume[b]}']))
        for lead in research_cycles(data["markets"], data["league"], data["names"],
                                    self.currency.currentData(), self.budget.value(), self.minimum.value()):
            label = " → ".join(data["names"][key] for key in lead["route"])
            outcome = "Not feasible at budget" if lead["profit"] is None else f'{lead["profit"]:+g} units (buffered)'
            parent = QTreeWidgetItem([label, f'{lead["gross_roi"]:.1f}%', outcome])
            self.research.addTopLevelItem(parent)
            for a, spent, b, received in lead["steps"]:
                parent.addChild(QTreeWidgetItem([f'{spent} {data["names"][a]} → {received} {data["names"][b]}']))
        if not self.research.topLevelItemCount():
            self.research.addTopLevelItem(QTreeWidgetItem(["No historical price disagreements above threshold"]))
        refs = reference_rates(data["markets"], data["league"])
        self.rates.setText("  |  ".join(
            f'1 {BASE_NAMES[r["have"]]} ≈ {r["average"]:.3g} {BASE_NAMES[r["want"]]} '
            f'(hourly {r["low"]:.3g}–{r["high"]:.3g})'
            for r in refs
        ) or "Base currency rates unavailable")
        rows = screen(
            data["markets"], data["league"], data["names"],
            starts=(self.currency.currentData(),),
            budget=self.budget.value(), min_roi=self.minimum.value(),
        )
        if self.average_mode.isChecked():
            conservative_routes = {row["route"] for row in rows}
            leads = screen(
                data["markets"], data["league"], data["names"],
                starts=(self.currency.currentData(),), budget=self.budget.value(),
                min_roi=self.minimum.value(), historical_average=True,
            )
            rows.extend(row for row in leads if row["route"] not in conservative_routes)
        prices = data.get("prices", {})
        if prices:
            rows = validate_reference_routes(rows, data["names"], prices)
            self.rates.setText(self.rates.text() + " | poe.ninja cross-check active")
        else:
            self.rates.setText(self.rates.text() + " | poe.ninja reference unavailable")
        for result in rows[:30]:
            start, _, middle, _ = result["route"]
            title = (
                f'{result["confidence"]} | {result["item_name"]} | {BASE_NAMES[start]} → '
                f'item → {BASE_NAMES[middle]} → {BASE_NAMES[start]}'
            )
            parent = QTreeWidgetItem([
                title, f'{result["roi"]:.1f}%',
                f'+{result["profit"]} {BASE_NAMES[start]} (spend {result["budget"]})',
                str(result["hourly_item_volume"]),
            ])
            self.tree.addTopLevelItem(parent)
            if "reference_deviation" in result:
                parent.addChild(QTreeWidgetItem([f'Maximum reference deviation: {result["reference_deviation"]:.1%}']))
            for have, spent, want, received in result["steps"]:
                a = data["names"].get(have, have.rsplit("/", 1)[-1])
                b = data["names"].get(want, want.rsplit("/", 1)[-1])
                parent.addChild(QTreeWidgetItem([f"{spent} {a} → {received} {b}"]))
            parent.addChild(QTreeWidgetItem([
                ("Hourly average prices minus 2% per leg; stock unverified, high risk."
                 if result["confidence"] == "average-price lead" else
                 "Worst hourly prices plus a further 2% adverse allowance per leg.")
            ]))
            parent.addChild(QTreeWidgetItem([
                "No live quotes or gold fee valuation. Verify in-game before trading."
            ]))
        if not rows:
            self.tree.addTopLevelItem(QTreeWidgetItem([
                "No matching historical leads. Try a larger budget or another starting currency."
            ]))
