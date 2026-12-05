"""Independent source availability and patch signals; no unverified route synthesis."""
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import unescape
SOURCES = {
 'Official news': 'https://www.pathofexile.com/news/rss',
 'POE2 Wiki': 'https://www.poe2wiki.net/wiki/Act_1',
 'Maxroll': 'https://maxroll.gg/poe2/getting-started',
 'Community guides': 'https://api.github.com/repos/CobraWeed/POE2LevelingGuides',
}
def probe(item):
    name,url=item
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'POE2-Overlay/29'})
        with urllib.request.urlopen(req,timeout=12) as r:
            s=r.read(750000).decode('utf-8','replace')
        titles=re.findall(r'<title[^>]*>(.*?)</title>',s,re.I|re.S)
        relevant=[unescape(re.sub('<[^>]+>','',t)).strip() for t in titles if re.search(r'patch|release|campaign|act |leveling',t,re.I)]
        return name+': reachable'+(' | '+relevant[0][:130] if relevant else '')
    except Exception as e:
        return name+': unavailable ('+type(e).__name__+')'
def check_sources():
    with ThreadPoolExecutor(max_workers=4) as pool:
        return '\n'.join(pool.map(probe,SOURCES.items()))
def patch_key(label):
    m=re.search(r'(?<!\d)(\d+)\.(\d+)(?:\.(\d+))?',str(label))
    return tuple(int(x or 0) for x in m.groups()) if m else (-1,-1,-1)
