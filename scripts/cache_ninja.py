import json
import time
import urllib.request
import urllib.parse

BASE = "https://poe.ninja/poe2/api/economy/"
def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Yogiz POE2 Overlay (https://github.com/kormanmike1-eng/POE2-Overlay)"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)

result = {"timestamp": time.time(), "leagues": {}}
for league in get("leagues")[:4]:
    prices = {}
    for category in ("Currency", "Fragments", "Abyss", "UncutGems", "LineageSupportGems", "Essences", "SoulCores", "Idols", "Runes", "Ritual", "Expedition", "Delirium", "Breach", "Verisium"):
        query = urllib.parse.urlencode({"league": league["id"], "type": category})
        data = get("exchange/current/overview?" + query)
        core = data["core"]
        items = {item["id"]: item["name"] for item in core["items"]}
        primary = core["primary"]
        for line in data["lines"]:
            name = items.get(line["id"])
            if name and line.get("primaryValue", 0) > 0:
                prices[name.casefold()] = line["primaryValue"]
        if primary in items:
            prices[items[primary].casefold()] = 1
        time.sleep(1)
    result["leagues"][league["name"]] = prices
with open("ninja-reference.json", "w", encoding="utf-8") as output:
    json.dump(result, output)
