"""Live smoke-test of public PoE2 market data sources (no game connection).

Run: python currency_source_smoke.py
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from currency_engine import BASE_IDS, reference_rates, screen, scout_names

SCOUT = "https://api.poe2scout.com/poe2/Leagues"
GGG = "https://web.poecdn.com/api/currency-exchange/poe2/"


def get(url):
    req = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "YogizPOE2Overlay-smoketest/1.0"}
    )
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.load(response)


def main():
    leagues = get(SCOUT)
    assert isinstance(leagues, list) and leagues, "No leagues"
    valid = [
        x["Value"] for x in leagues if isinstance(x, dict) and x.get("IsCurrent")
        and isinstance(x.get("Value"), str)
        and not x["Value"].lower().startswith("hc ")
        and "hardcore" not in x["Value"].lower()
        and "ssf" not in x["Value"].lower()
    ]
    assert valid, "No current league"
    now_hour = int(time.time() // 3600 * 3600)
    found = None
    for offset in range(1, 5):
        hour = now_hour - 3600 * offset
        try:
            payload = get(GGG + str(hour))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
        assert isinstance(payload, dict) and isinstance(payload.get("markets"), list), "GGG schema invalid"
        for league in valid:
            markets = [m for m in payload["markets"]
                       if isinstance(m, dict) and m.get("league") == league]
            if len(markets) >= 30:
                found = (league, hour, markets)
                break
        if found:
            break
    assert found, "No GGG hourly digest for a current league in last four hours"
    league, hour, markets = found
    pairs = get(SCOUT + "/" + urllib.parse.quote(league, safe="") + "/SnapshotPairs")
    assert isinstance(pairs, list) and len(pairs) >= 30, "POE2Scout pair data unavailable"
    names = scout_names(pairs)
    assert len(names) >= 10, "No matching currency metadata"
    rates = reference_rates(markets, league)
    assert rates, "No base currency rate matches GGG data"
    for item in rates:
        assert item["low"] <= item["average"] <= item["high"]
    candidates = screen(markets, league, names, starts=BASE_IDS, budget=80)
    print(
        f"PASS: league={league}, GGG_hour={hour}, books={len(markets)}, "
        f"names={len(names)}, base_rates={len(rates)}, "
        f"conservative_leads={len(candidates)}"
    )
    print("No trades executed. All leads are historical, and gold fees are not included.")


if __name__ == "__main__":
    main()
