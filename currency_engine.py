"""Historical exchange graph. No orders are placed."""
from collections import defaultdict
from fractions import Fraction

BASE = (
    'Metadata/Items/Currency/CurrencyModValues',
    'Metadata/Items/Currency/CurrencyAddModToRare',
    'Metadata/Items/Currency/CurrencyRerollRare',
)
NAMES = dict(zip(BASE, ('Divine Orb', 'Exalted Orb', 'Chaos Orb')))


def name(key):
    return NAMES.get(key, key.rsplit('/', 1)[-1])


def graph(markets, league):
    edges = {}
    for m in markets:
        if m.get('league') != league:
            continue
        pair = m.get('market_pair', [])
        if len(pair) != 2:
            continue
        a, b = pair
        # Historical aggregate executed volume ratio, NOT directional quotes.
        v = m.get('volume_traded', {})
        if v.get(a, 0) > 0 and v.get(b, 0) > 0:
            for x, y in ((a, b), (b, a)):
                edges[x, y] = (Fraction(v[y], v[x]), v[x], v[y])
    return edges


def trade(edge, capital):
    rate, volume, outvolume = edge
    spend = min(int(capital), volume)
    received = min(int(spend * rate), outvolume)
    if received <= 0:
        return 0, 0
    cost = -(-received * rate.denominator // rate.numerator)
    return cost, received


def scan(edges, capital=None, minimum=50, starts=BASE):
    adj = defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
    results = []
    for a in starts:
        for item in adj[a]:
            if item in BASE:
                continue
            for b in adj[item]:
                if b not in BASE or b == a or (a, b) not in edges:
                    continue
                limit = capital if capital is not None else min(
                    edges[a, item][1],
                    int(Fraction(edges[item, b][1], 1) / edges[a, item][0]),
                )
                cost, qty = trade(edges[a, item], limit)
                used, out = trade(edges[item, b], qty)
                if not cost or used != qty:
                    continue
                reference = edges[a, b][0] * cost
                roi = (Fraction(out, 1) / reference - 1) * 100
                if roi >= minimum:
                    results.append(dict(
                        route=(a, item, b),
                        steps=[(a, cost, item, qty), (item, used, b, out)],
                        roi=float(roi),
                        profit=float(out - reference),
                        volume=min(edges[a, item][1], edges[item, b][1]),
                        cost=cost,
                    ))
                if (b, a) in edges:
                    used2, back = trade(edges[b, a], out)
                    if used2 == out and back and (back - cost) * 100 >= minimum * cost:
                        results.append(dict(
                            route=(a, item, b, a),
                            steps=[(a, cost, item, qty), (item, used, b, out), (b, used2, a, back)],
                            roi=(back - cost) * 100 / cost,
                            profit=back - cost,
                            volume=min(edges[a, item][1], edges[item, b][1], edges[b, a][1]),
                            cost=cost,
                        ))
    return sorted(results, key=lambda x: x['roi'], reverse=True)
