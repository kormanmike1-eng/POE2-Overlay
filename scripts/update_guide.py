import json, urllib.request
from pathlib import Path
url='https://poe2speedrun.malura.de/overlay/guide.json'
with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'POE2-Overlay'}),timeout=30) as r:
    raw=r.read(2000001)
assert len(raw)<=2000000
d=json.loads(raw)
assert isinstance(d['meta'],dict) and isinstance(d['acts'],list) and len(d['steps'])>=5
assert all(isinstance(s['zone'],str) and isinstance(s['act'],int) and isinstance(s['text'],dict) for s in d['steps'])
p=Path('guide'); p.mkdir(exist_ok=True)
(p/'guide.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
