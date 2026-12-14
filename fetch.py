#!/usr/bin/env python3
"""第一步：收。

把 sources.yaml 里所有新闻源看一遍，只留下最近这段时间发的东西，
整理成一份「候选清单」交给下一步。

跑完会生成两个文件：
    data/candidates/2026-12-13.json           候选清单（给程序看）
    data/candidates/2026-12-13-headlines.md   标题清单（给人看，方便检查抓得对不对）

不花钱。这一步只用网络，不调用 AI。
"""

import gzip
import http.client
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "candidates"

BJ = ZoneInfo("Asia/Shanghai")   # 日期一律按北京时间算，GitHub 的机器是 UTC 时区

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

TAG_RE = re.compile(r"<[^>]+>")


def load_config():
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(ROOT / "sources.yaml", encoding="utf-8") as f:
        src = yaml.safe_load(f)
    return cfg, src


def read_sources(src):
    """把 sources.yaml 摊平成 [(名称, 地址, 分类)] 和 {名称: 条数上限}。

    sources.yaml 里每行长这样：  名称 | 地址
    用竖线分开，是为了让人好改、也不容易写错格式。
    """
    feeds = []
    skipped = []
    for category in ("中文", "英文", "官方", "社区", "研究"):
        for row in src.get(category) or []:
            line = str(row).strip()
            if "|" not in line:
                skipped.append(line)
                continue
            name, url = line.split("|", 1)
            name, url = name.strip(), url.strip()
            if name and url:
                feeds.append((name, url, category))
            else:
                skipped.append(line)
    if skipped:
        print(f"注意：有 {len(skipped)} 行格式不对，被跳过了（应该是「名称 | 地址」）：")
        for s in skipped[:5]:
            print(f"  {s}")
    caps = {str(k): int(v) for k, v in (src.get("单源上限") or {}).items()}
    return feeds, caps


def write_atomic(path, text):
    """先写临时文件再改名，中途断电也不会留下半截文件。"""
    tmp = path.parent / (path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def clean(s):
    if not s:
        return ""
    s = TAG_RE.sub(" ", s)
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
          .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
    return re.sub(r"\s+", " ", s).strip()


def fetch(url, timeout=18, retries=2):
    """抓一个地址，失败重试两次。服务器提前断开时用已收到的部分。"""
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept-Encoding": "gzip",
                "Accept": "application/rss+xml, application/atom+xml, "
                          "application/xml, text/xml, */*",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                try:
                    raw = r.read()
                except http.client.IncompleteRead as e:
                    raw = e.partial or b""
                if r.headers.get("Content-Encoding") == "gzip":
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
            if raw:
                return raw
            raise IOError("返回是空的")
        except Exception as e:
            last = e
            if i < retries:
                time.sleep(1.0)
    raise last


def parse_date(text):
    if not text:
        return None
    t = text.strip()
    try:
        d = parsedate_to_datetime(t)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            v = t.replace("Z", "+0000") if fmt.endswith("%z") else t
            d = datetime.strptime(v, fmt)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.astimezone(timezone.utc)
        except Exception:
            continue
    return None


def parse_items(raw):
    """先按标准格式解析；不成再用正则硬抠，很多中文源格式不规范。"""
    items = []
    try:
        root = ET.fromstring(raw)
    except Exception:
        root = None

    if root is not None:
        nodes = root.findall(".//item")
        atom = False
        if not nodes:
            nodes = root.findall("{http://www.w3.org/2005/Atom}entry")
            atom = True
        for it in nodes:
            if atom:
                title = it.findtext("{http://www.w3.org/2005/Atom}title")
                link = it.findtext("{http://www.w3.org/2005/Atom}link")
                if not link:
                    le = it.find("{http://www.w3.org/2005/Atom}link")
                    link = le.get("href") if le is not None else ""
                desc = (it.findtext("{http://www.w3.org/2005/Atom}summary")
                        or it.findtext("{http://www.w3.org/2005/Atom}content") or "")
                dtxt = (it.findtext("{http://www.w3.org/2005/Atom}published")
                        or it.findtext("{http://www.w3.org/2005/Atom}updated"))
            else:
                title = it.findtext("title")
                link = it.findtext("link") or ""
                if not link:
                    le = it.find("link")
                    link = le.get("href") if le is not None else ""
                desc = it.findtext("description") or ""
                dtxt = (it.findtext("pubDate")
                        or it.findtext("{http://purl.org/dc/elements/1.1/}date"))
            items.append((clean(title), clean(link), parse_date(dtxt), clean(desc)))
        return items

    text = raw.decode("utf-8", "ignore")
    for block in re.findall(r"<item[\s>].*?</item>", text, re.S):
        def grab(tag):
            m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", block, re.S)
            if not m:
                return ""
            return re.sub(r"^<!\[CDATA\[|\]\]>$", "", m.group(1).strip())
        title = clean(grab("title"))
        link = clean(grab("link"))
        if not link:
            m = re.search(r'<link[^>]*href="([^"]+)"', block)
            link = m.group(1) if m else ""
        desc = clean(grab("description"))
        dtxt = grab("pubDate") or grab("dc:date")
        items.append((title, link, parse_date(clean(dtxt)), desc))
    return items


def norm_title(t):
    """标题归一化，用来判重。同一件事被十家媒体转发，只留一条。"""
    return re.sub(r"[\s\W_]+", "", t.lower())[:60]


def run_one(feed, window, caps):
    name, url, cat = feed
    try:
        items = parse_items(fetch(url))
    except Exception as e:
        return {"source": name, "category": cat, "ok": False,
                "error": f"{type(e).__name__}: {str(e)[:60]}",
                "total": 0, "in_window": 0, "items": []}

    inwin = []
    for title, link, dt, desc in items:
        if not title or not link:
            continue
        if dt is None:          # 没有日期的丢掉，避免旧闻混进来
            continue
        if dt < window:
            continue
        inwin.append({
            "title": title, "url": link, "published": dt.isoformat(),
            "summary": desc[:300], "source": name, "category": cat,
        })

    inwin.sort(key=lambda x: x["published"], reverse=True)
    cap = caps.get(name)
    if cap:
        inwin = inwin[:cap]
    return {"source": name, "category": cat, "ok": True, "error": "",
            "total": len(items), "in_window": len(inwin), "items": inwin}


def main():
    cfg, src = load_config()
    feeds, caps = read_sources(src)
    if not feeds:
        sys.exit("sources.yaml 里一个新闻源都没有，检查一下格式")

    hours = int(cfg.get("时间窗口小时") or 24)
    if "--hours" in sys.argv:
        hours = int(sys.argv[sys.argv.index("--hours") + 1])

    now = datetime.now(timezone.utc)
    window = now - timedelta(hours=hours)
    DATA.mkdir(parents=True, exist_ok=True)

    with ThreadPoolExecutor(max_workers=16) as ex:
        results = list(ex.map(lambda f: run_one(f, window, caps), feeds))

    ok = [r for r in results if r["ok"]]
    bad = [r for r in results if not r["ok"]]

    seen_url, seen_title, pool = set(), set(), []
    dup = 0
    for r in sorted(ok, key=lambda x: x["source"]):
        for it in r["items"]:
            u = it["url"].rstrip("/")
            nt = norm_title(it["title"])
            if u in seen_url or (nt and nt in seen_title):
                dup += 1
                continue
            seen_url.add(u)
            seen_title.add(nt)
            pool.append(it)
    pool.sort(key=lambda x: x["published"], reverse=True)

    stamp = now.astimezone(BJ).strftime("%Y-%m-%d")
    payload = {
        "generated_at": now.astimezone().isoformat(),
        "date": stamp,
        "window_hours": hours,
        "stats": {
            "feeds_configured": len(feeds),
            "feeds_ok": len(ok),
            "feeds_failed": len(bad),
            "items_raw": sum(r["total"] for r in results),
            "items_after_dedup": len(pool),
            "duplicates_dropped": dup,
        },
        "by_source": sorted(
            [{"source": r["source"], "ok": r["ok"], "total": r["total"],
              "in_window": r["in_window"], "error": r["error"]} for r in results],
            key=lambda x: (-x["in_window"], x["source"])),
        "items": pool,
    }
    out = DATA / f"{stamp}.json"
    write_atomic(out, json.dumps(payload, ensure_ascii=False, indent=1))

    labels = {"官方": "官方一手", "中文": "中文媒体", "英文": "英文媒体",
              "社区": "技术社区", "研究": "论文与通讯"}
    lines = [f"# 候选清单 {stamp}", "",
             f"窗口 {hours} 小时｜{len(ok)}/{len(feeds)} 个源可用｜"
             f"抓到 {payload['stats']['items_raw']} 条｜去重后 {len(pool)} 条", ""]
    for cat in ("官方", "中文", "英文", "社区", "研究"):
        sub = [it for it in pool if it["category"] == cat]
        if not sub:
            continue
        lines.append(f"## {labels[cat]}（{len(sub)}）")
        for it in sub:
            hhmm = datetime.fromisoformat(it["published"]).astimezone(BJ).strftime("%m-%d %H:%M")
            lines.append(f"- {hhmm}｜{it['source']}｜{it['title']}")
        lines.append("")
    write_atomic(DATA / f"{stamp}-headlines.md", "\n".join(lines))

    s = payload["stats"]
    print(f"收：{s['feeds_ok']}/{s['feeds_configured']} 个源可用｜"
          f"抓到 {s['items_raw']} 条｜去重后 {len(pool)} 条")
    if bad:
        print(f"失效 {len(bad)} 个源：")
        for r in bad:
            print(f"  {r['source']}  {r['error']}")
    print(f"候选清单 → {out}")
    print(f"标题清单 → {DATA / f'{stamp}-headlines.md'}")


if __name__ == "__main__":
    main()
