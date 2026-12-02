#!/usr/bin/env python3
"""Hakee uutisotsikot RSS-syötteistä ja kirjoittaa news.json-tiedoston.
Käyttää vain Pythonin vakiokirjastoa. Muokkaa FEEDS-listaa omiin lähteisiisi.
Tarkista jokaisen lähteen käyttöehdot ennen julkaisua."""
import json, re, html, hashlib, sys, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

# (kategoria, nimi, osoite). Kategoriat: top, popular, sport, economy, world tai omasi.
FEEDS = {
  "fi": [
    ("top",     "Yle Uutiset",   "https://feeds.yle.fi/uutiset/v1/majorHeadlines/YLE_UUTISET.rss"),
    ("top",     "Ilta-Sanomat",  "https://www.is.fi/rss/tuoreimmat.xml"),
    ("top",     "Iltalehti",     "https://www.iltalehti.fi/rss/uutiset.xml"),
    ("popular", "Yle Uutiset",   "https://feeds.yle.fi/uutiset/v1/mostRead/YLE_UUTISET.rss"),
    ("sport",   "Yle Urheilu",   "https://feeds.yle.fi/uutiset/v1/recent.rss?publisherIds=YLE_URHEILU"),
    ("economy", "Ilta-Sanomat",  "https://www.is.fi/rss/taloussanomat.xml"),
  ],
  "en": [
    ("top",     "Yle News",      "https://feeds.yle.fi/uutiset/v1/majorHeadlines/YLE_NEWS.rss"),
    ("world",   "BBC News",      "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("world",   "The Guardian",  "https://www.theguardian.com/world/rss"),
    ("world",   "DW",            "https://rss.dw.com/rdf/rss-en-all"),
    ("world",   "Al Jazeera",    "https://www.aljazeera.com/xml/rss/all.xml"),
    ("world",   "NPR",           "https://feeds.npr.org/1001/rss.xml"),
    ("popular", "Yle News",      "https://feeds.yle.fi/uutiset/v1/mostRead/YLE_NEWS.rss"),
  ],
}
PER_FEED, MAX_TOTAL, SUMMARY_LEN = 6, 48, 190

def clean(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
    return re.sub(r"\s+", " ", t).strip()

def shorten(t, n):
    if len(t) <= n: return t
    return t[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"

def when(s):
    try:
        d = parsedate_to_datetime(s).astimezone(ZoneInfo("Europe/Helsinki"))
        return f"{d.day}.{d.month}. {d:%H:%M}"
    except Exception:
        return ""

def image(item):
    for el in item:
        tag = el.tag.split("}")[-1]
        u = (el.get("url", "") or "").replace("http://", "https://", 1)
        if tag in ("enclosure", "thumbnail", "content") and u.startswith("https://"):
            if "image" in el.get("type", "image") and not re.search(r"\.(mp3|mp4|m4a|mov|webm)(\?|$)", u):
                return u
    raw = html.unescape(ET.tostring(item, encoding="unicode"))
    m = re.search(r"<img[^>]+src=[\"'](https?://[^\"']+)", raw)
    return m.group(1).replace("http://", "https://", 1) if m else ""

def og_image(url):
    """Jos syötteessä ei ole kuvaa, haetaan jutun sivulta og:image-kuva."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 paiva-news-app"})
        with urllib.request.urlopen(req, timeout=15) as r:
            page = r.read(300000).decode("utf-8", "ignore")
    except Exception:
        return ""
    for pat in (r"<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']+)",
                r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+property=[\"']og:image[\"']"):
        m = re.search(pat, page)
        if m:
            return html.unescape(m.group(1)).replace("http://", "https://", 1)
    return ""

def read(cat, src, url):
    req = urllib.request.Request(url, headers={"User-Agent": "paiva-news-app/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        g = lambda k: (it.findtext(k) or "")
        link = g("link").strip()
        title = clean(g("title"))
        if not link or not title: continue
        out.append({"id": int(hashlib.md5(link.encode()).hexdigest()[:8], 16), "c": cat,
                    "src": src, "u": link, "m": when(g("pubDate")), "t": title,
                    "s": shorten(clean(g("description")), SUMMARY_LEN), "img": image(it)})
        if len(out) >= PER_FEED: break
    return out

result, total = {}, 0
for lang, feeds in FEEDS.items():
    lists = []
    for cat, src, url in feeds:
        try:
            lists.append(read(cat, src, url))
        except Exception as e:
            print("Virhe:", url, e, file=sys.stderr)
    seen, items = set(), []
    for i in range(PER_FEED):          # vuorotellen kustakin lähteestä, jotta lähteet sekoittuvat
        for lst in lists:
            if i < len(lst) and lst[i]["u"] not in seen:
                seen.add(lst[i]["u"]); items.append(lst[i])
    result[lang] = items[:MAX_TOTAL]; total += len(result[lang])

from concurrent.futures import ThreadPoolExecutor
missing = [x for v in result.values() for x in v if not x["img"]][:40]
if missing:
    with ThreadPoolExecutor(8) as ex:
        for x, img in zip(missing, ex.map(lambda x: og_image(x["u"]), missing)):
            x["img"] = img

if total == 0:
    print("Ei uutisia, news.json jätetään ennalleen.", file=sys.stderr); sys.exit(0)
with open("news.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=1)
print("Valmis:", {k: len(v) for k, v in result.items()})
