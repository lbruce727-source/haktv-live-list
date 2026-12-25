#!/usr/bin/env python3
from __future__ import annotations
import concurrent.futures
import datetime
import json
import re
import ssl
import urllib.request
from pathlib import Path

SOURCES = [
    ("🇩🇿 الجزائر", "https://iptv-org.github.io/iptv/countries/dz.m3u"),
    ("عربي", "https://iptv-org.github.io/iptv/languages/ara.m3u"),
    ("إسلامي", "https://iptv-org.github.io/iptv/categories/religious.m3u"),
    ("أخبار", "https://iptv-org.github.io/iptv/categories/news.m3u"),
    ("رياضة", "https://iptv-org.github.io/iptv/categories/sports.m3u"),
    ("أطفال", "https://iptv-org.github.io/iptv/categories/kids.m3u"),
    ("وثائقي", "https://iptv-org.github.io/iptv/categories/documentary.m3u"),
    ("أفلام", "https://iptv-org.github.io/iptv/categories/movies.m3u"),
    ("ترفيه", "https://iptv-org.github.io/iptv/categories/entertainment.m3u"),
    ("عام", "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8"),
]

BLOCKED = (
    "adult", "xxx", "porn", "18+", "+18", "nsfw", "erotic", "sex",
    "hentai", "playboy", "brazzers", "xvideos", "onlyfans", "إباحي", "سكس", "للكبار",
)

ATTR_RE = re.compile(r'([a-zA-Z0-9\-]+)="([^"]*)"')
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

def is_safe(name: str, group: str, url: str) -> bool:
    blob = f"{name} {group} {url}".lower()
    return not any(t in blob for t in BLOCKED)

def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "ABDELHAK-TV-Checker/10.6"})
    with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as r:
        return r.read().decode("utf-8", errors="ignore")

def parse_m3u(text: str, default_group: str):
    items, cur_name, cur_logo, cur_group, cur_id = [], "", "", default_group, ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            attrs = dict(ATTR_RE.findall(line))
            cur_logo = attrs.get("tvg-logo", "").strip()
            cur_id = attrs.get("tvg-id", "").strip()
            cur_group = attrs.get("group-title", "").strip() or default_group
            cur_name = line.split(",", 1)[1].strip() if "," in line else "قناة"
        elif line.startswith("http://") or line.startswith("https://"):
            if is_safe(cur_name, cur_group, line):
                items.append({"name": cur_name or "قناة", "group": cur_group, "default_group": default_group, "logo": cur_logo, "tvg_id": cur_id, "url": line})
            cur_name, cur_logo, cur_group, cur_id = "", "", default_group, ""
    return items

def check_stream(item):
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        req = urllib.request.Request(item["url"], headers={"User-Agent": "ABDELHAK-TV-Checker/10.6", "Range": "bytes=0-1024"})
        with urllib.request.urlopen(req, timeout=5.5, context=SSL_CTX) as r:
            if 200 <= getattr(r, "status", 200) < 400:
                ms = int((datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds() * 1000)
                return True, max(ms, 1)
    except Exception:
        pass
    return False, 9999

def prio(item):
    b = f"{item['default_group']} {item['group']} {item['name']}".lower()
    if "الجزائر" in b or "algeria" in b or "entv" in b or "echourouk" in b or "ennahar" in b: r = 0
    elif "عربي" in b or "arab" in b or "mbc" in b or "jazeera" in b: r = 1
    elif "رياضة" in b or "sport" in b: r = 2
    elif "إسلامي" in b or "quran" in b or "قرآن" in b: r = 3
    elif "أخبار" in b or "news" in b: r = 4
    elif "أطفال" in b or "kids" in b: r = 5
    else: r = 6
    return (r, item.get("ping_ms", 9999), item["name"].lower())

def main():
    seen, cands = set(), []
    for lbl, src in SOURCES:
        try:
            for ch in parse_m3u(fetch_text(src), lbl):
                if ch["url"] not in seen:
                    seen.add(ch["url"])
                    cands.append(ch)
        except Exception as e:
            print(f"[WARN] {src}: {e}")
    cands.sort(key=prio)
    to_check = cands[:1200]
    online = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=28) as ex:
        futs = {ex.submit(check_stream, c): c for c in to_check}
        for f in concurrent.futures.as_completed(futs):
            c = futs[f]
            ok, ping = f.result()
            if ok:
                c["ping_ms"] = ping
                online.append(c)
    online.sort(key=prio)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["#EXTM3U", f"# Updated by ABDELHAK TV Bot at {ts} ({len(online)} online)"]
    for ch in online:
        nm = ch["name"].replace("\n", " ").strip()
        grp = ch["default_group"].replace('"', "'")
        lg = ch["logo"].replace('"', "")
        tid = ch["tvg_id"].replace('"', "")
        lines.append(f'#EXTINF:-1 tvg-id="{tid}" tvg-logo="{lg}" group-title="{grp}",{nm}')
        lines.append(ch["url"])
    Path("master.m3u").write_text("\n".join(lines) + "\n", encoding="utf-8")
    Path("channels.json").write_text(json.dumps({"updated_at": ts, "total_checked": len(to_check), "online_count": len(online), "channels": [{"name": c["name"], "group": c["default_group"], "logo": c["logo"], "url": c["url"], "ping_ms": c.get("ping_ms", 0)} for c in online]}, ensure_ascii=False, indent=2), encoding="utf-8")
    Path("status.json").write_text(json.dumps({"updated_at": ts, "total_checked": len(to_check), "online_count": len(online)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] {len(online)} online channels saved")

if __name__ == "__main__":
    main()
