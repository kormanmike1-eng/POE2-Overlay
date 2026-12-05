"""Independent source availability and patch signals; no unverified route synthesis."""
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.parse import urljoin, urlparse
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

GUY_GUIDES = (
 'https://mobalytics.gg/poe-2/guides/act-1-guide-guythatdies',
 'https://mobalytics.gg/poe-2/guides/guythatdies-how-to-complete-act-2',
)
def discover_guy_guides():
    """Discover linked guides, verify author and act title; never execute page content."""
    pending=list(GUY_GUIDES)
    visited=set()
    found={}
    while pending and len(visited)<12:
        url=pending.pop(0)
        if url in visited:continue
        visited.add(url)
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'Yogiz POE2 Overlay guide reference'})
            with urllib.request.urlopen(req,timeout=10) as response:
                page=response.read(2000000).decode('utf-8','replace')
            title=re.search(r'<title[^>]*>(.*?)</title>',page,re.I|re.S)
            match=re.search(r'(?:complete|guide to)\s+act\s+(\d+)',unescape(title.group(1)),re.I) if title else None
            if match and re.search(r'GuyThatDies',page,re.I):
                found[int(match.group(1))]=url
            for href in re.findall(r'href=["\']([^"\']+)["\']',page,re.I):
                link=urljoin(url,unescape(href)).split('?')[0].split('#')[0]
                parsed=urlparse(link)
                if parsed.scheme=='https' and parsed.netloc=='mobalytics.gg' and parsed.path.startswith('/poe-2/guides/') and re.search(r'guythatdies|act-[0-9]',parsed.path,re.I) and link not in visited and link not in pending:
                    pending.append(link)
        except Exception:continue
    return found
