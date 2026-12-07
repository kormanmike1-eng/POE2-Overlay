"""Conservative PoE2 Currency Exchange scanner using official completed hourly digests.

Never interprets hourly average prices or historical stock as a live executable offer.
The separate market books, price extremes, and traded volume must all agree.
"""
from dataclasses import dataclass
from math import floor, isfinite
from typing import Mapping

DIV = "Metadata/Items/Currency/CurrencyModValues"
EX = "Metadata/Items/Currency/CurrencyAddModToRare"
CHA = "Metadata/Items/Currency/CurrencyRerollRare"
BASE_IDS = (DIV, EX, CHA)
BASE_NAMES = {DIV: "Divine Orb", EX: "Exalted Orb", CHA: "Chaos Orb"}


def positive(value):
    try:
        number = float(value)
        return number if isfinite(number) and number > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class Book:
    pair: tuple[str, str]
    volume: dict
    minimum_stock: dict
    ranges: tuple[dict, dict]

    def pessimistic(self, have: str, want: str):
        if {have, want} != set(self.pair):
            return None
        try:
            rates = [positive(r[want]) / positive(r[have]) for r in self.ranges]
            average = positive(self.volume[want]) / positive(self.volume[have])
            if min(rates) <= average <= max(rates):
                return min(rates)
        except (TypeError, ValueError, KeyError, ZeroDivisionError):
            pass
        return None


def build_books(markets: list[dict], league: str):
    books = {}
    duplicates = set()
    for market in markets:
        if not isinstance(market, dict) or market.get("league") != league:
            continue
        pair = market.get("market_pair")
        if (not isinstance(pair, list) or len(pair) != 2
                or not all(isinstance(a, str) and a for a in pair)
                or pair[0] == pair[1]):
            continue
        try:
            volume, stock = market["volume_traded"], market["lowest_stock"]
            lo, hi = market["lowest_ratio"], market["highest_ratio"]
            if not all(isinstance(v, dict) for v in (volume, stock, lo, hi)):
                continue
            if any(positive(volume.get(k)) is None for k in pair):
                continue
            # Zero historical stock is useful for displaying a reference rate,
            # but will still reject the trade itself during screening.
            if any(not isfinite(float(stock[k])) or float(stock[k]) < 0 for k in pair):
                continue
            if any(positive(r.get(k)) is None for r in (lo, hi) for k in pair):
                continue
        except (TypeError, KeyError, ValueError, OverflowError):
            continue
        key = frozenset(pair)
        if key in books:
            duplicates.add(key)
            continue
        books[key] = Book(tuple(pair), volume, stock, (lo, hi))
    for key in duplicates:
        del books[key]
    return books


def screen(markets: list[dict], league: str, names: Mapping[str, str], *,
           starts=BASE_IDS, budget=10, min_roi=3.0, adverse_buffer=.02,
           max_hourly_use=.1, max_minimum_stock_use=.5,
           min_item_traded=20, max_roi=40.0, historical_average=False):
    """Screen whole-unit, closed cycles at the WORST prices actually seen that hour.

    Unavailable extremes, ambiguous books, missing stock, or illiquid markets
    cause rejection. Gold fees cannot be valued in tradeable currency and are
    intentionally excluded from the estimated currency profit.
    """
    if not isinstance(budget, int) or budget <= 0 or not (0 <= adverse_buffer < 1):
        return []
    if not (0 < max_hourly_use <= 1 and 0 < max_minimum_stock_use <= 1):
        return []
    books = build_books(markets, league)
    by_base = {}
    for key, book in books.items():
        if len(key & set(BASE_IDS)) == 1:
            base = next(iter(key & set(BASE_IDS)))
            item = next(iter(key - {base}))
            by_base.setdefault(item, {})[base] = book
    outcomes = []
    for item, available_bases in by_base.items():
        if item not in names or len(available_bases) < 2:
            continue
        for start in starts:
            if start not in available_bases:
                continue
            for middle, second in available_bases.items():
                if start == middle:
                    continue
                first = available_bases[start]
                third = books.get(frozenset((middle, start)))
                if third is None:
                    continue
                route = (start, item, middle, start)
                legs = (first, second, third)
                rates = [leg.pessimistic(a, b) for leg, a, b
                         in zip(legs, route, route[1:])]
                if historical_average:
                    rates = [positive(leg.volume.get(b)) / positive(leg.volume.get(a))
                             for leg, a, b in zip(legs, route, route[1:])]
                if any(rate is None for rate in rates):
                    continue
                # Budget is an upper bound, not a requirement to spend it all.
                # Smaller lots can fit thin markets when the full budget cannot.
                best = None
                sizes = set(range(1, min(budget, 60) + 1))
                sizes.update(max(1, budget * k // 60) for k in range(1, 61))
                for spend in sorted(sizes):
                    current = spend
                    steps = []
                    for leg, have, want, rate in zip(legs, route, route[1:], rates):
                        received = floor(current * rate * (1.0 - adverse_buffer) + 1e-10)
                        available_have = positive(leg.volume.get(have))
                        available_want = positive(leg.volume.get(want))
                        minimum_stock = positive(leg.minimum_stock.get(want))
                        if (received < 1 or available_have is None or available_want is None
                                or (not historical_average and minimum_stock is None)
                                or current > floor(available_have * max_hourly_use)
                                or received > floor(available_want * max_hourly_use)
                                or (not historical_average and received > floor(minimum_stock * max_minimum_stock_use))):
                            break
                        steps.append((have, current, want, received))
                        current = received
                    if len(steps) != 3:
                        continue
                    if min(positive(first.volume.get(item)) or 0,
                           positive(second.volume.get(item)) or 0) < min_item_traded:
                        continue
                    profit = current - spend
                    roi = profit * 100 / spend
                    if profit <= 0 or roi < min_roi or roi > max_roi:
                        continue
                    candidate = {
                        "route": route, "steps": steps, "roi": roi,
                        "profit": profit, "budget": spend,
                        "item_name": names[item],
                        "hourly_item_volume": min(int(first.volume[item]), int(second.volume[item])),
                        "gold_cost": None, "confidence": "average-price lead" if historical_average else "buffered historical",
                    }
                    if best is None or (candidate["profit"], candidate["roi"]) > (best["profit"], best["roi"]):
                        best = candidate
                if best is not None:
                    outcomes.append(best)
    outcomes.sort(key=lambda row: (row["profit"], row["hourly_item_volume"]), reverse=True)
    return outcomes


def scout_names(pairs):
    names = dict(BASE_NAMES)
    for market in pairs:
        for key in ("CurrencyOne", "CurrencyTwo"):
            entry = market.get(key, {}) if isinstance(market, dict) else {}
            if not isinstance(entry, dict):
                continue
            identifier, name = entry.get("BaseItemTypeId"), entry.get("Text")
            if isinstance(identifier, str) and identifier and isinstance(name, str) and name.strip():
                names[identifier] = name.strip()
    return names


def reference_rates(markets: list[dict], league: str):
    """Grounded hourly exchange reference ranges for the three base pairs."""
    books = build_books(markets, league)
    pairs = ((DIV, EX), (DIV, CHA), (CHA, EX))
    result = []
    for have, want in pairs:
        book = books.get(frozenset((have, want)))
        if book is None:
            continue
        try:
            lo = book.pessimistic(have, want)
            if lo is None:
                continue
            bounds = [
                positive(r[want]) / positive(r[have])
                for r in book.ranges
            ]
            average = positive(book.volume[want]) / positive(book.volume[have])
            if not (min(bounds) <= average <= max(bounds)):
                continue
            result.append({
                "have": have, "want": want,
                "average": average, "low": min(bounds), "high": max(bounds),
            })
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    return result


def validate_reference_routes(rows, names, prices, tolerance=.25):
    """Compare each observed trade rate against independent reference values."""
    accepted = []
    for row in rows:
        deviations = []
        for have, spent, want, received in row["steps"]:
            a = positive(prices.get(names.get(have, "").casefold()))
            b = positive(prices.get(names.get(want, "").casefold()))
            if a is None or b is None:
                break
            deviations.append(abs((received / spent) / (a / b) - 1))
        if len(deviations) == len(row["steps"]) and max(deviations) <= tolerance:
            accepted.append(dict(row, reference_deviation=max(deviations)))
    return accepted


def research_cycles(markets, league, names, start, budget, min_roi=3, max_legs=4):
    """Rank historical price disagreements before applying whole-unit feasibility.
    A reciprocal hourly average is not a bid/ask quote.
    """
    from math import ceil
    graph = {}
    for book in build_books(markets, league).values():
        for a, b in (book.pair, book.pair[::-1]):
            if a not in names or b not in names:
                continue
            rate = book.volume[b] / book.volume[a]
            graph.setdefault(a, {})[b] = (rate, book)
    rows = []
    def walk(path, multiplier):
        a = path[-1]
        for b, (rate, book) in graph.get(a, {}).items():
            if b == start:
                if len(path) < 3:
                    continue
                gross = (multiplier * rate - 1) * 100
                if not min_roi <= gross <= 200:
                    continue
                route = tuple(path + [start])
                steps = []
                current = budget
                for x, y in zip(route, route[1:]):
                    r, edge = graph[x][y]
                    received = floor(current * r * .98)
                    if received < 1 or current > edge.volume[x] or received > edge.volume[y]:
                        break
                    steps.append((x, current, y, received))
                    current = received
                feasible = len(steps) == len(route)-1
                rows.append(dict(route=route, gross_roi=gross, steps=steps if feasible else [],
                                 roi=(current/budget-1)*100 if feasible else None,
                                 profit=current-budget if feasible else None,
                                 volume=min(graph[x][y][1].volume[y] for x,y in zip(route,route[1:]))))
            elif len(path) < max_legs and b not in path:
                walk(path+[b], multiplier*rate)
    if budget > 0:
        walk([start], 1.0)
    return sorted(rows, key=lambda r:r["gross_roi"], reverse=True)[:100]
